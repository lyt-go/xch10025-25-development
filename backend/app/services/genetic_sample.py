"""遗传样本领域服务：L2链中间节点(救护→遗传样本→种群普查)。

实验室送检名额按自然日只有 1 个。名额状态拆成两种，避免"预约"被误当成"已使用"：
- 补证留用：送检待办已登记、但还没有具体救护个体的有效采集凭据，名额先为它留用；
- 实际送检：凭据已核实、样本已真正送到实验室，占用当天唯一名额并生成一份送检凭据。

同一样本重复提交送检只返回原有凭据，不重复占用名额。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

LAB_QUOTA_KEY = "实验室送检名额"
LAB_DAILY_CAPACITY = 1

QUOTA_FIELD = "名额占用"
TODO_FIELD = "补证请求"
SHIFT_FIELD = "交接班次"
SENT_DATE_FIELD = "送检日期"
RECEIPT_FIELD = "送检凭据"
ARRANGEMENT_FIELD = "送检安排"
USED_EVIDENCE_FIELD = "实际使用凭据"

QUOTA_RESERVED = "补证留用"
QUOTA_ACTUAL = "实际送检"

# 采集凭据：实验室接收样本前必须核实的三项实际采集记录。
EVIDENCE_FIELDS = ("采集方法", "采集日期", "采集人")

PENDING_STATUSES = ("待采集", "已采集", "已入库")


def _is_non_rescue(entry: dict[str, Any]) -> bool:
    """没有救护档案、但采集凭据完整的野外采集记录，可视为来源已说明。"""
    note = str(entry.get("备注说明") or "")
    if "野外追踪采集" in note or "野外采集" in note:
        return True
    return bool(str(entry.get("采集方法") or "").strip()) and entry.get("status") == "已入库"


def lab_today() -> str:
    return date.today().isoformat()


def rescue_shift(rescue_rows: list[dict[str, Any]]) -> str:
    """实际经手班：以救护记录上的救护人为准。"""
    handler = str((rescue_rows[0].get("救护人") if rescue_rows else "") or "").strip()
    return f"{handler}班" if handler else "待指定经手班"


class GeneticSampleService(BaseModuleService):
    MODULE = "genetic_sample"
    ENTITY = "样本档案"
    LIST_FIELDS = [
        "样本编号", "来源个体", "样本类型", "采集方法", "保存条件", "采集人", "采集日期", "备注说明",
        "补证请求", "名额占用", "交接班次", "送检日期", "送检凭据", "送检安排", "实际使用凭据",
    ]
    REQUIRED_FIELDS = ["样本编号", "来源个体", "样本类型"]
    STATUS_ORDER = ["待采集", "已采集", "已入库", "已送检"]
    ACTION_RULES = {
        "登记样本": "已采集",
        "样本入库": "已入库",
        "送检分析": "已送检",
        "登记送检待办": None,
        "补录采集凭据": None,
        "取消送检待办": None,
        "顺延送检": None,
    }
    NEGATIVE_ACTIONS = []

    CROSS_VALIDATE = {
        "来源个体": ("rescue_record", "救护对象", None),
    }

    # ── 待办与名额 ──
    def evidence_gaps(self, entry: dict[str, Any]) -> list[str]:
        """返回该申请尚缺的采集凭据项（中文可读字段）。"""
        gaps = []
        if not str(entry.get("采集方法") or "").strip():
            gaps.append("采集方法")
        if not str(entry.get("采集日期") or "").strip():
            gaps.append("采集日期")
        if not str(entry.get("采集人") or "").strip():
            gaps.append("采集人")
        species_part = str(entry.get("来源个体", "")).split("#")[0].strip()
        rescue_rows = self.find_module_entities("rescue_record", "救护对象", str(entry.get("来源个体", "")))
        if not rescue_rows and not _is_non_rescue(entry):
            gaps.append("救护交接记录")
        elif rescue_rows and rescue_rows[0].get("status") == "待救护":
            gaps.append("救护开始记录")
        return gaps

    def _rescue_for(self, entry: dict[str, Any]) -> dict[str, Any] | None:
        rows = self.find_module_entities("rescue_record", "救护对象", str(entry.get("来源个体", "")))
        return rows[0] if rows else None

    def _sync_rescue(self, entry: dict[str, Any]) -> None:
        """把采集凭据状态回写到救护交接详情，两个入口看到同一事实。"""
        rescue = self._rescue_for(entry)
        if not rescue:
            return
        rescue["交接班次"] = entry.get(SHIFT_FIELD) or rescue_shift([rescue])
        gaps = self.evidence_gaps(entry)
        if gaps:
            rescue["采集凭据"] = f"缺少：{'、'.join(gaps)}"
        else:
            rescue["采集凭据"] = (
                f"已核实：{entry.get('采集方法')}／{entry.get('采集日期')}／采集人{entry.get('采集人')}"
            )
        rescue["送检待办"] = (
            f"{entry.get('样本编号')} {entry.get('status')}"
            f"{'；' + str(entry.get(ARRANGEMENT_FIELD)) if entry.get(ARRANGEMENT_FIELD) else ''}"
        )

    def _ensure_todo(self, entry: dict[str, Any], *, reason: str = "") -> str:
        """登记/刷新一条送检补证待办，返回交给经手班的说明。"""
        gaps = self.evidence_gaps(entry)
        rescue = self._rescue_for(entry)
        entry[SHIFT_FIELD] = entry.get(SHIFT_FIELD) or rescue_shift([rescue] if rescue else [])
        entry[TODO_FIELD] = (
            f"待{'、'.join(gaps)}" if gaps else "采集凭据已齐，待送检"
        )
        used = self._quota_used_today()
        if used is not None and used["id"] != entry.get("id") and entry.get("status") != "已送检":
            # 名额已被别人实际使用：待办继续保留，但不能再为它留着今天的名额。
            entry[QUOTA_FIELD] = ""
            entry[ARRANGEMENT_FIELD] = (
                f"今日名额已由{used.get('来源个体')}（{used.get('样本编号')}）实际送检使用；"
                "本申请保留原编号，补齐凭据后顺延至下一开放送检名额"
            )
        elif reason:
            entry[ARRANGEMENT_FIELD] = reason
        elif not rescue and not _is_non_rescue(entry):
            # 来源个体还没核实，不能替它占住实验室名额。
            entry[QUOTA_FIELD] = ""
            entry[ARRANGEMENT_FIELD] = "来源未核实，暂不能占用送检名额"
        elif not entry.get(QUOTA_FIELD):
            entry[QUOTA_FIELD] = QUOTA_RESERVED
        entry["pending"] = True
        self._sync_rescue(entry)
        return (
            f"已登记送检补证待办：{entry[TODO_FIELD]}；补证请求已交给{entry[SHIFT_FIELD]}"
        )

    # ── 名额快照 ──
    def quota_snapshot(self, day: str | None = None) -> dict[str, Any]:
        day = day or lab_today()
        rows = store.rows(self.MODULE)
        actual = [
            r for r in rows
            if r.get(QUOTA_FIELD) == QUOTA_ACTUAL and str(r.get(SENT_DATE_FIELD) or "") == day
        ]
        reserved = [
            r for r in rows
            if r.get(QUOTA_FIELD) == QUOTA_RESERVED and r.get("status") in PENDING_STATUSES
        ]
        holders = []
        for row in actual + reserved:
            holders.append({
                "id": row["id"],
                "样本编号": row.get("样本编号"),
                "来源个体": row.get("来源个体"),
                "名额占用": row.get(QUOTA_FIELD),
                "补证请求": row.get(TODO_FIELD, ""),
                "交接班次": row.get(SHIFT_FIELD, ""),
                "送检凭据": row.get(RECEIPT_FIELD, ""),
            })
        if actual:
            state = "已实际使用"
            note = (
                f"今日实验室送检名额已由{actual[0].get('来源个体')}"
                f"（{actual[0].get('样本编号')}）实际送检占用，凭据 {actual[0].get(RECEIPT_FIELD)}"
            )
        elif reserved:
            state = "为补证留用"
            note = (
                f"今日实验室送检名额为补证中的{reserved[0].get('来源个体')}"
                f"（{reserved[0].get('样本编号')}）留用：{reserved[0].get(TODO_FIELD)}"
            )
        else:
            state = "空闲"
            note = "今日实验室送检名额尚未占用"
        return {
            "key": LAB_QUOTA_KEY,
            "date": day,
            "capacity": LAB_DAILY_CAPACITY,
            "used": len(actual),
            "remaining": 0 if actual else LAB_DAILY_CAPACITY,
            "state": state,
            "note": note,
            "holders": holders,
        }

    def _quota_used_today(self, day: str | None = None) -> dict[str, Any] | None:
        day = day or lab_today()
        for row in store.rows(self.MODULE):
            if row.get(QUOTA_FIELD) == QUOTA_ACTUAL and str(row.get(SENT_DATE_FIELD) or "") == day:
                return row
        return None

    # ── 动作 ──
    def create_entry(self, values: dict[str, Any]):
        with store.edit_many(self.MODULE, "rescue_record"):
            return self._create_entry(values)

    def run_action(self, entry_id: int, action: str, values: dict[str, Any] | None = None):
        # 采集凭据回写救护交接详情，两个模块必须一次性提交。
        values = {str(k): v for k, v in (values or {}).items() if isinstance(v, (str, int, float))}
        with store.edit_many(self.MODULE, "rescue_record"):
            return self._run_action(entry_id, action, values)
    def _run_action(self, entry_id: int, action: str, values: dict[str, Any] | None = None):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        values = values or {}
        animal = str(entry.get("来源个体", ""))

        if action == "登记送检待办":
            if entry.get("status") == "已送检":
                return None, f"该申请已送检（凭据 {entry.get(RECEIPT_FIELD)}），无需重复登记"
            rescue = self._rescue_for(entry)
            if rescue is None:
                entry[SHIFT_FIELD] = "待指定经手班"
                entry[TODO_FIELD] = "待核实来源个体对应的救护交接记录"
                entry[ARRANGEMENT_FIELD] = "来源未核实，暂不能占用送检名额"
                entry["pending"] = True
                return None, (
                    f"来源个体「{animal}」在救护记录中未核实，已登记来源补证待办；"
                    "请先补齐该个体实际救护交接记录后再登记送检名额"
                )
            used = self._quota_used_today()
            if used is not None and used["id"] != entry_id:
                note = self._ensure_todo(
                    entry,
                    reason=f"今日名额已由{used.get('来源个体')}实际送检使用，本申请保留并顺延至下一开放名额",
                )
                return None, note + "；不能重复使用今日名额"
            note = self._ensure_todo(entry)
            return entry, note + f"；今日名额为{animal}留用"

        if action == "取消送检待办":
            if entry.get("status") == "已送检":
                return None, "已实际送检的申请不能取消"
            entry[QUOTA_FIELD] = ""
            entry[TODO_FIELD] = ""
            entry[ARRANGEMENT_FIELD] = "送检待办已取消，可随时重新登记"
            self._sync_rescue(entry)
            return entry, "送检补证待办已取消，名额不再为它留用"

        if action == "补录采集凭据":
            if entry.get("status") == "已送检":
                return None, "样本已送检，采集凭据不能再改"
            # 只接受本次记录自己的采集凭据，不能借用其他个体的样本资料。
            borrowed = [
                row.get("样本编号")
                for row in store.rows(self.MODULE)
                if row["id"] != entry_id and str(row.get("样本编号") or "").strip() in str(values)
            ]
            if borrowed:
                return None, f"采集凭据引用了其他个体的样本「{borrowed[0]}」，不能用于本申请"
            # 凭据必须描述本记录自己的采集事实；来源个体不一致时不能借用其他动物的记录。
            for field in ("来源个体", "样本编号"):
                claimed = str(values.get(field) or "").strip()
                if claimed and claimed != str(entry.get(field) or "").strip():
                    return None, (
                        f"{field}「{claimed}」与本次送检待办（{entry.get(field)}）不一致，"
                        "不能用其他个体的记录补齐采集凭据"
                    )
            for field in EVIDENCE_FIELDS:
                if str(values.get(field) or "").strip():
                    entry[field] = str(values[field]).strip()
            gaps = self.evidence_gaps(entry)
            if gaps:
                self._ensure_todo(entry)
                return None, f"采集凭据仍不完整：缺少{'、'.join(gaps)}，补证请求已交给{entry.get(SHIFT_FIELD)}"
            used = self._quota_used_today()
            if used is not None and used["id"] != entry_id and entry.get("status") != "已送检":
                entry[QUOTA_FIELD] = ""
                entry[ARRANGEMENT_FIELD] = (
                    f"今日名额已由{used.get('来源个体')}（{used.get('样本编号')}）实际使用；"
                    "本申请保留原编号，凭据已补齐，可顺延至下一开放送检名额"
                )
            elif entry.get(QUOTA_FIELD) != QUOTA_ACTUAL:
                entry[QUOTA_FIELD] = QUOTA_RESERVED
            if entry.get("status") == "待采集":
                # 凭据补录即代表采集事实已登记，才能继续办入库/送检。
                entry["status"] = "已采集"
            entry[TODO_FIELD] = "采集凭据已齐，待入库后送检"
            entry["pending"] = entry.get("status") != "已送检"
            self._sync_rescue(entry)
            return entry, (
                f"采集凭据已补齐（{'／'.join(str(entry.get(f)) for f in EVIDENCE_FIELDS)}）；"
                f"已通知{entry.get(SHIFT_FIELD)}，可从原送检待办继续办理"
                f"{'；' + str(entry.get(ARRANGEMENT_FIELD)) if entry.get(ARRANGEMENT_FIELD) else ''}"
            )

        if action == "顺延送检":
            if entry.get("status") == "已送检":
                return None, "该样本已实际送检，无需顺延"
            used = self._quota_used_today()
            if used is None:
                return None, "今日名额尚未被使用，可直接从原待办办理送检"
            entry[QUOTA_FIELD] = ""
            entry[ARRANGEMENT_FIELD] = (
                f"今日名额已由{used.get('来源个体')}（{used.get('样本编号')}）实际使用；"
                "本申请保留原编号，顺延至下一开放送检名额"
            )
            entry["pending"] = True
            self._sync_rescue(entry)
            return entry, entry[ARRANGEMENT_FIELD]

        if action == "登记样本":
            for field in EVIDENCE_FIELDS:
                if str(values.get(field) or "").strip():
                    entry[field] = str(values[field]).strip()
            gaps = self.evidence_gaps(entry)
            if "采集日期" in gaps:
                self._ensure_todo(entry)
                return None, f"请先填写采集日期；补证请求已交给{entry.get(SHIFT_FIELD)}"
            if gaps:
                self._ensure_todo(entry)
                return None, f"采集凭据不完整：缺少{'、'.join(gaps)}；补证请求已交给{entry.get(SHIFT_FIELD)}"
            entry["status"] = "已采集"
            entry["pending"] = True
            if self._quota_used_today() is not None and entry.get("status") != "已送检":
                entry[ARRANGEMENT_FIELD] = entry.get(ARRANGEMENT_FIELD) or (
                    "今日名额已被其他有效申请使用；本申请保留，顺延至下一开放送检名额"
                )
                entry[QUOTA_FIELD] = ""
            entry[TODO_FIELD] = "采集凭据已齐，待入库后送检"
            self._sync_rescue(entry)
            return entry, f"{self.ENTITY}已登记样本"

        if action == "样本入库":
            if not entry.get("保存条件"):
                return None, "请先填写保存条件"
            gaps = self.evidence_gaps(entry)
            if gaps:
                self._ensure_todo(entry)
                return None, (
                    f"缺少有效采集凭据（{'、'.join(gaps)}），不能办理入库；"
                    f"补证请求已交给{entry.get(SHIFT_FIELD)}"
                )
            rescue_rows = self.find_module_entities("rescue_record", "救护对象", animal)
            if rescue_rows and rescue_rows[0].get("status") == "待救护":
                return None, f"来源个体「{animal}」救护状态为「待救护」，请先开始救护后再登记样本入库"
            entry["status"] = "已入库"
            entry["pending"] = True
            entry[TODO_FIELD] = "采集凭据已核实，待送检"
            self._sync_rescue(entry)
            return entry, f"{self.ENTITY}已样本入库，实际使用凭据：{self._evidence_text(entry)}"

        if action == "送检分析":
            return self._send_to_lab(entry)

        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

    @staticmethod
    def _evidence_text(entry: dict[str, Any]) -> str:
        return "／".join(str(entry.get(f) or "—") for f in EVIDENCE_FIELDS)

    def _send_to_lab(self, entry: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        # 同一次申请重复到达：返回原有的唯一凭据，不再占用名额。
        if entry.get("status") == "已送检" or entry.get(RECEIPT_FIELD):
            entry.setdefault(QUOTA_FIELD, QUOTA_ACTUAL)
            entry["status"] = "已送检"
            entry["pending"] = False
            self._sync_rescue(entry)
            return entry, (
                f"该申请已送检，最终送检凭据为 {entry.get(RECEIPT_FIELD)}（同一次申请不重复生成凭据）"
            )

        if entry.get("status") != "已入库":
            gaps = self.evidence_gaps(entry)
            detail = f"缺少{'、'.join(gaps)}" if gaps else "尚未入库"
            if gaps:
                self._ensure_todo(entry)
                return None, (
                    f"实验室不能接收来源未经核实的样本：{detail}；"
                    f"已保留送检补证待办并交给{entry.get(SHIFT_FIELD)}"
                )
            # 凭据齐全但还没入库：保留待办，补齐入库后从原申请继续办理。
            self._ensure_todo(entry)
            return None, (
                f"样本尚未完成入库，不能送检；已保留原送检待办（{entry.get('样本编号')}），"
                f"请先办理入库后再从该待办送检"
            )

        gaps = self.evidence_gaps(entry)
        if gaps:
            self._ensure_todo(entry)
            return None, (
                f"实验室不能接收来源未经核实的样本：缺少{'、'.join(gaps)}；"
                f"已保留送检补证待办并交给{entry.get(SHIFT_FIELD)}"
            )

        used = self._quota_used_today()
        if used is not None and used["id"] != entry["id"]:
            entry[QUOTA_FIELD] = ""
            entry[ARRANGEMENT_FIELD] = (
                f"今日名额已由{used.get('来源个体')}（{used.get('样本编号')}）实际使用；"
                "本申请保留原编号，补齐凭据后顺延至下一开放送检名额"
            )
            entry["pending"] = True
            self._sync_rescue(entry)
            return None, (
                f"今日实验室送检名额已被{used.get('来源个体')}（{used.get('样本编号')}）使用，"
                "不能对同一天同一名额重复发送；已从原申请登记顺延安排："
                f"{entry[ARRANGEMENT_FIELD]}"
            )

        # 名额若被其他补证待办留用，有效资料齐全的申请优先实际使用；
        # 被顶替的待办不消耗名额，转为顺延安排，避免两次送检共用同一名额。
        for other in store.rows(self.MODULE):
            if other["id"] == entry["id"]:
                continue
            if other.get(QUOTA_FIELD) == QUOTA_RESERVED and other.get("status") != "已送检":
                other[QUOTA_FIELD] = ""
                other[ARRANGEMENT_FIELD] = (
                    f"今日名额已由{entry.get('来源个体')}（{entry.get('样本编号')}）实际送检使用；"
                    "原补证待办保留，补齐凭据后顺延至下一开放送检名额"
                )
                other["pending"] = True
                self._sync_rescue(other)

        day = lab_today()
        receipt = f"LAB-{day.replace('-', '')}-{entry.get('样本编号')}"
        entry[QUOTA_FIELD] = QUOTA_ACTUAL
        entry[SENT_DATE_FIELD] = day
        entry[RECEIPT_FIELD] = receipt
        entry[USED_EVIDENCE_FIELD] = self._evidence_text(entry)
        entry[TODO_FIELD] = ""
        entry[ARRANGEMENT_FIELD] = "已实际送检，无需顺延"
        entry["status"] = "已送检"
        entry["pending"] = False
        entry["abnormal"] = False
        self._sync_rescue(entry)
        return entry, (
            f"{self.ENTITY}已送检分析，送检凭据 {receipt}；"
            f"实际使用的采集凭据：{entry[USED_EVIDENCE_FIELD]}"
        )

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [f for f in self.REQUIRED_FIELDS if not str(values.get(f, "")).strip()]
        if missing:
            return None, missing

        sample_code = str(values.get("样本编号", "")).strip()
        existing = store.rows(self.MODULE)
        dup = [r for r in existing if str(r.get("样本编号", "")) == sample_code]
        if dup:
            return None, [f"样本编号「{sample_code}」已存在(记录ID:{dup[0]['id']})"]

        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        gaps = self.evidence_gaps(entry)
        if gaps or values.get(TODO_FIELD) or values.get(QUOTA_FIELD):
            if values.get(SHIFT_FIELD):
                entry[SHIFT_FIELD] = str(values[SHIFT_FIELD])
            self._ensure_todo(entry)
            if values.get(ARRANGEMENT_FIELD):
                entry[ARRANGEMENT_FIELD] = str(values[ARRANGEMENT_FIELD])
            self._sync_rescue(entry)
        rows.append(entry)
        return entry, []

    # ── 待办 / 交接查询 ──
    def lab_todos(self) -> dict[str, Any]:
        todos = []
        for row in store.rows(self.MODULE):
            if row.get("status") == "已送检":
                continue
            gaps = self.evidence_gaps(row)
            rescue = self._rescue_for(row)
            # 仍在办理中的申请都保留入口：缺凭据、名额留用、或已登记顺延安排。
            if not gaps and row.get(QUOTA_FIELD) != QUOTA_RESERVED and not row.get(ARRANGEMENT_FIELD):
                continue
            todos.append({
                "id": row["id"],
                "样本编号": row.get("样本编号"),
                "来源个体": row.get("来源个体"),
                "status": row.get("status"),
                "missing": gaps,
                "补证请求": f"待{'、'.join(gaps)}" if gaps else row.get(TODO_FIELD, ""),
                "交接班次": row.get(SHIFT_FIELD) or rescue_shift([rescue] if rescue else []),
                "名额占用": row.get(QUOTA_FIELD, ""),
                "送检安排": row.get(ARRANGEMENT_FIELD, ""),
                "救护记录ID": rescue["id"] if rescue else None,
                "救护交接": rescue,
            })
        quota = self.quota_snapshot()
        return {"todos": todos, "total": len(todos), "quota": quota}

    def handover_detail(self, rescue_id: int) -> dict[str, Any] | None:
        rescue = store.find("rescue_record", rescue_id)
        if rescue is None:
            return None
        animal = str(rescue.get("救护对象", ""))
        samples = store.rows(self.MODULE)
        linked = [
            row for row in samples
            if str(row.get("来源个体", "")) == animal
        ]
        todo = []
        for row in linked:
            gaps = self.evidence_gaps(row) if row.get("status") != "已送检" else []
            todo.append({
                "id": row["id"],
                "样本编号": row.get("样本编号"),
                "status": row.get("status"),
                "missing": gaps,
                "采集凭据": self._evidence_text(row) if not gaps else f"缺少：{'、'.join(gaps)}",
                "交接班次": row.get(SHIFT_FIELD) or rescue_shift([rescue]),
                "名额占用": row.get(QUOTA_FIELD, ""),
                "送检安排": row.get(ARRANGEMENT_FIELD, ""),
                "送检凭据": row.get(RECEIPT_FIELD, ""),
                "实际使用凭据": row.get("实际使用凭据", ""),
            })
        quota = self.quota_snapshot()
        return {
            "rescue": rescue,
            "shift": rescue.get("交接班次") or rescue_shift([rescue]),
            "samples": todo,
            "missing": todo[0]["missing"] if todo else ["遗传样本记录"],
            "quota": quota,
        }
