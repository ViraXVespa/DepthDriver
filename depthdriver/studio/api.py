"""Studio JSON routes. One function per route; the HTTP handler maps method + path here."""
from __future__ import annotations

import re
import threading
import time
from urllib.parse import parse_qs, urlparse

from depthdriver.config.host import who
from depthdriver.core import flow
from depthdriver.core.jobs import ACTIVE, GpuBusy, Job, Registry
from depthdriver.core.status import now_minute
from depthdriver.data import add_link as data_link
from depthdriver.data import add_pair_record as data_pair_add
from depthdriver.data import add_ref as data_ref_add
from depthdriver.data import add_ref_rule as data_ref_rule_add
from depthdriver.data import add_signature as data_signature_add
from depthdriver.data import approve_fill as data_fill_approve
from depthdriver.data import create_subject as data_create
from depthdriver.data import ingest_cell_catalog as data_refs_ingest
from depthdriver.data import lift_facet_refs as data_refs_lift_facet
from depthdriver.data import place_ref as data_ref_place
from depthdriver.data import plate_ref as data_ref_plate
from depthdriver.data import reject_fill as data_fill_reject
from depthdriver.data import remove_family as data_family_remove
from depthdriver.data import remove_pair_record as data_pair_remove
from depthdriver.data import remove_ref as data_ref_remove
from depthdriver.data import remove_ref_rule as data_ref_rule_remove
from depthdriver.data import remove_signature as data_signature_remove
from depthdriver.data import seed_ref as data_ref_seed
from depthdriver.data import set_family as data_family_set
from depthdriver.data import set_fields as data_set_fields
from depthdriver.data import set_many as data_set_many
from depthdriver.data import tag_ref as data_ref_tag
from depthdriver.data import update_link as data_link_update
from depthdriver.data import write_data_export as data_write_export
from depthdriver.data.bodyroute import build_sprite_read as data_build_sprite_read
from depthdriver.data.dataset import write_dataset as data_write_dataset
from depthdriver.data.lora import register_lora as data_register_lora
from depthdriver.data.sheet import compose_sheet as data_sheet_compose
from depthdriver.data.sheet import lock_sheet as data_sheet_lock
from depthdriver.data.sheet import unlock_sheet as data_sheet_unlock
from depthdriver.data.sheet import verify_sheet as data_sheet_verify
from depthdriver.data.travel import export_subject as data_export_subject
from depthdriver.data.travel import import_subject as data_import_subject
from depthdriver.data.voice import add_voice_ref_rule as data_voice_rule_add
from depthdriver.data.voice import build_subject_profile as data_voice_profile
from depthdriver.data.voice import confirm_subject_profile as data_voice_confirm
from depthdriver.data.voice import recast_subject_voice as data_voice_recast
from depthdriver.data.voice import remove_voice_ref_rule as data_voice_rule_remove
from depthdriver.data.voice import seat_voice_ref as data_voice_add
from depthdriver.studio import ref_families as studio_ref_families
from depthdriver.studio import ref_fills as studio_ref_fills
from depthdriver.studio import ref_rules as studio_ref_rules
from depthdriver.data import find as data_find
from depthdriver.data import get as data_get
from depthdriver.data import graph as data_graph
from depthdriver.data import linked_flags
from depthdriver.data import remove_subject as data_remove_subject
from depthdriver.data import set_field as data_set
from depthdriver.data import tag_pool as data_tags
from depthdriver.data import upload_lore as data_upload_lore

from .backend import ApiError, Backend, NotWired
from .substrate import Substrate

PREFIX = "/api/studio"
# Actions that build on earlier work: if something earlier changed, the page asks first.
SOFT_CMDS = {"review", "correct", "tune", "frame", "smooth", "body", "edit"}


def _ticker_watcher(watch: dict) -> dict:
    """The smoke watcher's present work, in the header ticker's terms
    (issue #888): the watch's activity record — running or reviewing a
    named case, or waiting between cases — carried beside the server's
    queue read, so the ticker's words can name the watcher's work as
    work. A live watch whose record names no activity (a watch from
    before activity recording) reads "live": a watch is running, and
    the ticker may not call the studio idle over it, but it does not
    guess at work the record does not name."""
    activity = watch.get("activity") or {}
    kind = activity.get("kind")
    if kind in ("running", "reviewing"):
        label = activity.get("label") or activity.get("case")
        # The ticker's short form of the same name (issue #1042):
        # the case label's "(studio action…)" suffix distinguishes
        # an action's own case from its territory cases in print,
        # but at ticker width it cost the name itself — the running
        # words truncated to a fraction under the header's shed
        # order. The projection is the one place the ticker's form
        # is decided, so the short label rides beside the full one;
        # the popover keeps the full label.
        short = label.split(" (studio action")[0] if label else label
        return {"kind": kind,
                "label": label,
                "short_label": short,
                "since": activity.get("since")}
    if kind == "waiting":
        # The waiting carries its start too: the ticker reads it to
        # tell a watch that just paused between cases from one that
        # has waited past the Smoke page's own warning threshold
        # (issue #1036) — without it, a stalled watch and a fresh
        # pause were the same record. It also carries its reason —
        # the watch's own plain words for its blocker (issue
        # #1039) — so the indicator that relays the watcher's
        # information (issue #1066) can say what the wait is for,
        # not only that it is waiting.
        return {"kind": "waiting", "since": activity.get("since"),
                "reason": activity.get("reason")}
    return {"kind": "live"}


class Api:
    def __init__(self, backend: Backend, registry: Registry, *,
                 substrate: Substrate | None = None) -> None:
        self.b = backend
        self.jobs = registry
        # The substrate stamp is captured here, at the studio's build —
        # the moment the serving process starts is the moment its code
        # is fixed (issue #843). A handed-in stamp is the tests' and
        # the demo build's seam.
        self.substrate = substrate if substrate is not None else Substrate()
        self._start_lock = threading.Lock()
        sid = r"(?P<sid>[a-z0-9_-]+)"
        self.routes = [
            ("GET", r"/info", self.info),
            ("POST", r"/me", lambda q, body: self.b.set_me(body)),
            ("GET", r"/comfy", self.comfy),
            ("GET", r"/prompts", lambda q, body: self.b.prompts()),
            ("GET", r"/coverage", lambda q, body: self.b.coverage()),
            ("GET", r"/subjects", lambda q, body: {"subjects": self.b.list_subjects()}),
            ("POST", r"/subjects", lambda q, body: {"subject": self.b.create(body)}),
            ("GET", r"/data", lambda q, body: {"subjects": data_find(self.b.store, q.get("type"), q.get("tag"), q.get("name"))}),
            ("GET", rf"/data/(?P<type>[a-z0-9_-]+)/(?P<sid>[a-z0-9_-]+)/graph", lambda q, body, type, sid: data_graph(self.b.store, type, sid)),
            ("GET", rf"/data/(?P<type>[a-z0-9_-]+)/(?P<sid>[a-z0-9_-]+)/tags", lambda q, body, type, sid: data_tags(self.b.store, type, sid)),
            ("GET", rf"/data/(?P<type>[a-z0-9_-]+)/(?P<sid>[a-z0-9_-]+)/tag-suggestions", lambda q, body, type, sid: self.b.suggest_tags(type, sid)),
            ("GET", rf"/data/(?P<type>[a-z0-9_-]+)/(?P<sid>[a-z0-9_-]+)", lambda q, body, type, sid: {"subject": data_get(self.b.store, type, sid)}),
            ("POST", r"/data/lore/upload", lambda q, body: {"subject": self.b.upload_lore(body)}),
            ("POST", rf"/data/(?P<type>[a-z0-9_-]+)/(?P<sid>[a-z0-9_-]+)/links", lambda q, body, type, sid: {"subject": self.data_add_link(type, sid, str(body.get("rel") or ""), str(body.get("target") or ""), props=body.get("props") or {}, by=body.get("by") or who(), about=body.get("about") or None, phase=body.get("phase") or None, from_kind=body.get("from_kind") or False, to_kind=body.get("to_kind") or False, participation=body.get("participation") or None)}),
            ("POST", rf"/data/(?P<type>[a-z0-9_-]+)/(?P<sid>[a-z0-9_-]+)/remove", lambda q, body, type, sid: {"removed": self.data_remove_subject(type, sid, by=body.get("by") or who())}),
            ("POST", rf"/data/(?P<type>[a-z0-9_-]+)/(?P<sid>[a-z0-9_-]+)", lambda q, body, type, sid: self.data_set(type, sid, body)),
            ("GET", rf"/subjects/{sid}", lambda q, body, sid: self.show(sid)),
            ("GET", rf"/subjects/{sid}/run-plan", lambda q, body, sid: self.b.run_plan(
                sid, q.get("step") or "", q.get("cmd") or "",
                pick=[p.strip() for p in (q.get("pick") or "").split(",") if p.strip()],
                drop=[p.strip() for p in (q.get("drop") or "").split(",") if p.strip()],
                working=int(q.get("working") or 0))),
            ("POST", rf"/subjects/{sid}/steps/(?P<step>[a-z0-9_.-]+)", lambda q, body, sid, step: self.b.set_step(sid, step, body)),
            ("POST", rf"/subjects/{sid}/compile", lambda q, body, sid: self.b.compile_chain(sid)),
            ("POST", rf"/subjects/{sid}/chain", lambda q, body, sid: self.b.set_chain(sid, body)),
            ("POST", rf"/subjects/{sid}/preview", lambda q, body, sid: self.b.set_preview(sid, body)),
            ("POST", rf"/subjects/{sid}/overrides", lambda q, body, sid: self.b.set_overrides(sid, body)),
            ("POST", rf"/subjects/{sid}/sections/(?P<sec>[a-z0-9_.-]+)", lambda q, body, sid, sec: self.b.save_section(sid, sec, body)),
            ("POST", rf"/subjects/{sid}/links", lambda q, body, sid: {"subject": self.b.link(sid, body)}),
            ("POST", rf"/subjects/{sid}/mark", lambda q, body, sid: {"subject": self.b.mark(sid, body)}),
            ("POST", rf"/subjects/{sid}/clear", lambda q, body, sid: {"subject": self.b.clear_flag(sid, body)}),
            ("POST", rf"/subjects/{sid}/reference", lambda q, body, sid: {"reference": self.b.set_reference(sid, body)}),
            ("POST", rf"/subjects/{sid}/refs/upload", lambda q, body, sid: self.b.refs_add_upload(sid, body)),
            ("POST", rf"/subjects/{sid}/refs/kept", lambda q, body, sid: self.b.refs_add_kept(sid, body)),
            ("POST", rf"/subjects/{sid}/refs/place", lambda q, body, sid: self.b.refs_place(sid, body)),
            ("POST", rf"/subjects/{sid}/refs/remove", lambda q, body, sid: self.b.refs_remove(sid, body)),
            ("POST", rf"/subjects/{sid}/refs/seed", lambda q, body, sid: self.b.refs_seed(sid, body)),
            ("GET", r"/refs/families", lambda q, body: studio_ref_families.families_payload(self.b)),
            ("POST", r"/refs/families", lambda q, body: studio_ref_families.save_family(self.b, body)),
            ("POST", r"/refs/families/remove", lambda q, body: studio_ref_families.remove_family_decl(self.b, body)),
            ("POST", rf"/subjects/{sid}/refs/lift", lambda q, body, sid: studio_ref_families.lift_facet(self.b, sid, body)),
            ("POST", rf"/subjects/{sid}/refs/rules", lambda q, body, sid: studio_ref_rules.save_rules(self.b, sid, body)),
            ("POST", rf"/subjects/{sid}/refs/rules/preview", lambda q, body, sid: studio_ref_rules.preview_rule(self.b, sid, body)),
            ("GET", rf"/subjects/{sid}/refs/fill", lambda q, body, sid: studio_ref_fills.fill_status(self.b, sid)),
            ("POST", rf"/subjects/{sid}/refs/fill", lambda q, body, sid: studio_ref_fills.start_fill_run(self.b, sid, body)),
            ("POST", rf"/subjects/{sid}/refs/fill/cancel", lambda q, body, sid: studio_ref_fills.cancel_fill_run(self.b, sid)),
            ("POST", rf"/subjects/{sid}/refs/fill/approve", lambda q, body, sid: studio_ref_fills.approve(self.b, sid, body)),
            ("POST", rf"/subjects/{sid}/refs/fill/reject", lambda q, body, sid: studio_ref_fills.reject(self.b, sid, body)),
            ("POST", rf"/subjects/{sid}/ingest-source", lambda q, body, sid: self.b.ingest_source(sid, body)),
            ("POST", rf"/subjects/{sid}/ingest-preview", lambda q, body, sid: self.b.ingest_preview(sid, body)),
            ("POST", rf"/subjects/{sid}/stills", lambda q, body, sid: self.b.set_still_state(sid, body)),
            ("GET", r"/status", lambda q, body: {"marks": self.b.marks(), "build_file": self.b.rel(self.b.layout.build)}),
            ("POST", r"/status", lambda q, body: self.b.set_mark(body)),
            ("POST", r"/models", lambda q, body: self.b.set_model(body)),
            ("POST", r"/style/loras", lambda q, body: self.b.set_style_loras(body)),
            ("POST", r"/style/pack", lambda q, body: self.b.set_pack(body)),
            ("GET", r"/scenarios", lambda q, body: self.b.scenarios()),
            ("GET", r"/scenarios/find", lambda q, body: self.b.find_scenarios(q.get("q") or "")),
            ("GET", r"/scenarios/(?P<scid>[a-z0-9_-]+)", lambda q, body, scid: self.b.scenario_report(scid)),
            ("POST", r"/scenarios/(?P<scid>[a-z0-9_-]+)/preview", lambda q, body, scid: self.b.scenario_preview(scid, body)),
            ("POST", r"/scenarios/(?P<scid>[a-z0-9_-]+)/apply", lambda q, body, scid: self.b.apply_scenario(scid, body)),
            ("POST", r"/status/notes/delete", lambda q, body: self.b.delete_note(body)),
            ("GET", r"/build", lambda q, body: self.b.build()),
            ("GET", r"/recipes/(?P<type>[a-z0-9_-]+)/(?P<step>[a-z0-9_.-]+)", lambda q, body, type, step: {"recipe": self.b.recipe(type, step)}),
            ("POST", r"/recipes/(?P<type>[a-z0-9_-]+)/(?P<step>[a-z0-9_.-]+)", lambda q, body, type, step: self.b.save_recipe(type, step, body)),
            ("GET", r"/verify", lambda q, body: self.b.verify()),
            ("GET", r"/smoke", lambda q, body: self.b.smoke()),
            ("GET", r"/bench", lambda q, body: self.b.bench()),
            ("POST", r"/bench/run", lambda q, body: self.b.bench_run(body)),
            ("POST", r"/bench/cancel", lambda q, body: self.b.bench_cancel()),
            ("GET", r"/hardware", lambda q, body: {"hardware": self.b.hardware()}),
            ("POST", r"/hardware/profiles", lambda q, body: self.b.hardware_create_profile(body)),
            ("POST", r"/hardware/active", lambda q, body: self.b.hardware_set_active(body)),
            ("POST", r"/hardware/download", lambda q, body: self.b.hardware_download(body)),
            ("POST", r"/smoke/notes", lambda q, body: self.b.smoke_note_add(str(body.get("case") or ""), body)),
            ("POST", r"/smoke/notes/(?P<nid>[0-9a-f]+)/edit", lambda q, body, nid: self.b.smoke_note_edit(str(body.get("case") or ""), nid, body)),
            ("POST", r"/smoke/notes/(?P<nid>[0-9a-f]+)/resolve", lambda q, body, nid: self.b.smoke_note_resolve(str(body.get("case") or ""), nid, body)),
            ("POST", r"/smoke/notes/(?P<nid>[0-9a-f]+)/delete", lambda q, body, nid: self.b.smoke_note_delete(str(body.get("case") or ""), nid)),
            ("POST", r"/smoke/review", lambda q, body: self.b.smoke_review(str(body.get("case") or ""), body)),
            ("POST", r"/smoke/skip", lambda q, body: self.b.smoke_skip(str(body.get("case") or ""), body)),
            ("POST", r"/smoke/known/attach", lambda q, body: self.b.smoke_known_attach(str(body.get("case") or ""), body)),
            ("POST", r"/smoke/known/detach", lambda q, body: self.b.smoke_known_detach(str(body.get("case") or ""), body)),
            ("POST", r"/smoke/known/park", lambda q, body: self.b.smoke_known_park(str(body.get("case") or ""), body)),
            ("POST", r"/smoke/known/unpark", lambda q, body: self.b.smoke_known_unpark(str(body.get("case") or ""), body)),
            ("GET", r"/feedback", lambda q, body: {"reports": self.b.feedback_list(), "new": self.b.feedback_new_count(),
                                                  "checker_misses": self.b.checker_miss_counts()}),
            ("POST", r"/feedback", lambda q, body: self.b.file_feedback(body)),
            ("POST", r"/feedback/(?P<rid>[0-9a-f]{8})/seen", lambda q, body, rid: self.b.feedback_seen(rid, body)),
            ("GET", r"/jobs", lambda q, body: {"jobs": [self._asks(r) for r in self.jobs.rows()]}),
            ("POST", r"/jobs", self.start_job),
            ("GET", r"/jobs/(?P<jid>[a-f0-9]+)", self.job),
            ("POST", r"/jobs/(?P<jid>[a-f0-9]+)/cancel", self.cancel_job),
            ("POST", r"/jobs/(?P<jid>[a-f0-9]+)/worked", self.worked),
            ("POST", r"/jobs/(?P<jid>[a-f0-9]+)/seen", self.job_seen),
        ]

    def handle(self, method: str, raw_path: str, body: dict) -> tuple[int, dict]:
        url = urlparse(raw_path)
        path = url.path[len(PREFIX):] or "/"
        query = {k: v[-1] for k, v in parse_qs(url.query).items()}
        for m, pattern, fn in self.routes:
            match = re.fullmatch(pattern, path)
            if match and m == method:
                try:
                    return 200, fn(query, body, **match.groupdict())
                except ApiError as exc:
                    return exc.status, {"error": exc.message, **exc.extra}
                except ValueError as exc:
                    return 400, {"error": str(exc)}
        return 404, {"error": f"no route {method} {url.path}"}

    def data_set(self, type_id: str, sid: str, body: dict) -> dict:
        """One facet edit through the data layer, with the linked subjects it
        flagged "Might need a look" — the same `flagged` list a section save
        answers, so the studio can say who was told either way."""
        signer = body.get("by") or who()
        doc = self._data_op(lambda: data_set(self.b.store, type_id, sid,
                                             str(body.get("path") or ""), body.get("value"),
                                             by=signer, gate=self._section_gate))
        return {"subject": doc, "flagged": linked_flags(self.b.store, sid, by=signer)}

    # ---- the data operations (DD #2873) --------------------------------------
    # The Studio's operations for the data-shaped writes: the agent
    # surface and the `dd data` CLI call these, never the data writers
    # themselves. Each operation's body is the data writer, called on
    # the Studio's store; a refusal reaches the caller as the Studio's
    # error, in the writer's own words. The set family carries the
    # Studio's step gate (below), so a write through any of these
    # operations is judged by the one rule set.

    def _data_op(self, call):
        try:
            return call()
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None

    def _section_gate(self, doc: dict, step: str) -> None:
        """The Studio's set gate in the form the set writers' gate hook
        takes (DD #2873): the gate's refusal in plain words — the steps
        route carries the same refusal with its gate metadata."""
        try:
            self.b.require_unlocked(doc, step)
        except ApiError as exc:
            raise ValueError(exc.message) from None

    def data_create(self, type_id: str, name: str, subject_id: str | None = None,
                    template: str | None = None, by: str | None = None) -> dict:
        return self._data_op(lambda: data_create(self.b.store, type_id, name,
                                                 subject_id=subject_id, template=template, by=by))

    def data_set_fields(self, type_id: str, sid: str, items: object, by: str | None = None) -> dict:
        return self._data_op(lambda: data_set_fields(self.b.store, type_id, sid, items,
                                                     by=by, gate=self._section_gate))

    def data_set_many(self, type_id: str | None, tag: str | None, name: str | None,
                      path: str, value: object, by: str | None = None) -> dict:
        return self._data_op(lambda: data_set_many(self.b.store, type_id, tag, name, path, value,
                                                   by=by, gate=self._section_gate))

    def data_add_link(self, type_id: str, sid: str, rel: str, target: str,
                      props: dict | None = None, by: str | None = None,
                      about: str | None = None, phase: dict | None = None,
                      from_kind: bool = False, to_kind: bool = False,
                      participation: str | None = None) -> dict:
        return self._data_op(lambda: data_link(self.b.store, type_id, sid, rel, target,
                                               props=props, by=by, about=about, phase=phase,
                                               from_kind=from_kind, to_kind=to_kind,
                                               participation=participation))

    def data_update_link(self, type_id: str, sid: str, rel: str, target: str,
                         props: dict | None = None, by: str | None = None,
                         about: str | None = None, phase: dict | None = None) -> dict:
        return self._data_op(lambda: data_link_update(self.b.store, type_id, sid, rel, target,
                                                      props=props, by=by, about=about, phase=phase))

    def data_remove_subject(self, type_id: str, sid: str, by: str | None = None) -> dict:
        return self._data_op(lambda: data_remove_subject(self.b.store, type_id, sid, by=by))

    def data_upload_lore(self, filename: str, text: str, name: str | None = None,
                         by: str | None = None) -> dict:
        return self._data_op(lambda: data_upload_lore(self.b.store, filename, text,
                                                      name=name, by=by))

    def data_pair_add(self, type_id: str, sid: str, record: dict, by: str | None = None) -> dict:
        return self._data_op(lambda: data_pair_add(self.b.store, type_id, sid, record, by=by))

    def data_pair_remove(self, type_id: str, sid: str, target: str, claim: str | None = None,
                         about_rel: str | None = None, by: str | None = None) -> dict:
        return self._data_op(lambda: data_pair_remove(self.b.store, type_id, sid, target,
                                                      claim=claim, about_rel=about_rel, by=by))

    def data_sheet_compose(self, type_id: str, sid: str, spec: dict, by: str | None = None) -> dict:
        return self._data_op(lambda: data_sheet_compose(self.b.store, type_id, sid, spec, by=by))

    def data_sheet_lock(self, type_id: str, sid: str, by: str | None = None,
                        version: object = None) -> dict:
        return self._data_op(lambda: data_sheet_lock(self.b.store, type_id, sid, by=by, version=version))

    def data_sheet_unlock(self, type_id: str, sid: str, version: object = None) -> dict:
        return self._data_op(lambda: data_sheet_unlock(self.b.store, type_id, sid, version=version))

    def data_sheet_verify(self, type_id: str, sid: str) -> list:
        return self._data_op(lambda: data_sheet_verify(self.b.store, type_id, sid))

    def data_refs_add(self, type_id: str, sid: str, file: object, family: str | None = None,
                      slot: str | None = None, source_kind: str = "provided",
                      by: str | None = None, replace: bool = False,
                      tags: object = None, plate: bool = False) -> dict:
        return self._data_op(lambda: data_ref_add(self.b.store, type_id, sid, file,
                                                  family=family, slot=slot,
                                                  source_kind=source_kind, by=by,
                                                  replace=replace, tags=tags, plate=plate))

    def data_refs_tag(self, type_id: str, sid: str, name: str, add: object = None,
                      remove: object = None, set: object = None, by: str | None = None) -> dict:
        return self._data_op(lambda: data_ref_tag(self.b.store, type_id, sid, name,
                                                  add=add, remove=remove, set=set, by=by))

    def data_refs_plate(self, type_id: str, sid: str, name: str, plate: bool = True,
                        by: str | None = None) -> dict:
        return self._data_op(lambda: data_ref_plate(self.b.store, type_id, sid, name,
                                                    plate=plate, by=by))

    def data_refs_place(self, type_id: str, sid: str, name: str, family: str | None = None,
                        slot: str | None = None, by: str | None = None) -> dict:
        return self._data_op(lambda: data_ref_place(self.b.store, type_id, sid, name,
                                                    family=family, slot=slot, by=by))

    def data_refs_remove(self, type_id: str, sid: str, name: str, by: str | None = None) -> dict:
        return self._data_op(lambda: data_ref_remove(self.b.store, type_id, sid, name, by=by))

    def data_refs_seed(self, type_id: str, sid: str, name: str, slot: str = "front",
                       by: str | None = None) -> dict:
        return self._data_op(lambda: data_ref_seed(self.b.store, type_id, sid, name,
                                                   slot=slot, by=by))

    def data_refs_signature_add(self, type_id: str, sid: str, name: str, label: str | None = None,
                                words: object = None, by: str | None = None) -> dict:
        return self._data_op(lambda: data_signature_add(self.b.store, type_id, sid, name,
                                                        label=label, words=words, by=by))

    def data_refs_signature_remove(self, type_id: str, sid: str, name: str,
                                   by: str | None = None) -> dict:
        return self._data_op(lambda: data_signature_remove(self.b.store, type_id, sid, name, by=by))

    def data_refs_family_set(self, family: dict) -> dict:
        return self._data_op(lambda: data_family_set(self.b.game, family))

    def data_refs_family_remove(self, family: dict) -> dict:
        return self._data_op(lambda: data_family_remove(self.b.game, family))

    def data_refs_lift_facet(self, type_id: str, sid: str, by: str | None = None) -> dict:
        return self._data_op(lambda: data_refs_lift_facet(self.b.store, type_id, sid, by=by))

    def data_refs_ingest(self, type_id: str, rows: object, folder: object,
                         by: str | None = None) -> dict:
        return self._data_op(lambda: data_refs_ingest(self.b.store, type_id, rows, folder, by=by))

    def data_refs_rule_add(self, type_id: str, sid: str, rule: dict, by: str | None = None) -> dict:
        return self._data_op(lambda: data_ref_rule_add(self.b.store, type_id, sid, rule, by=by))

    def data_refs_rule_remove(self, type_id: str, sid: str, number: object,
                              by: str | None = None) -> dict:
        return self._data_op(lambda: data_ref_rule_remove(self.b.store, type_id, sid, number, by=by))

    def data_refs_fill_approve(self, type_id: str, sid: str, name: str,
                               by: str | None = None) -> dict:
        return self._data_op(lambda: data_fill_approve(self.b.store, type_id, sid, name, by=by))

    def data_refs_fill_reject(self, type_id: str, sid: str, name: str, reason: str,
                              by: str | None = None) -> dict:
        return self._data_op(lambda: data_fill_reject(self.b.store, type_id, sid, name, reason, by=by))

    def data_voice_add(self, type_id: str, sid: str, citation: object, family: str | None = None,
                       slot: str | None = None, source_kind: str = "provided",
                       provenance: object = None, by: str | None = None) -> dict:
        return self._data_op(lambda: data_voice_add(self.b.store, type_id, sid, citation,
                                                    family=family, slot=slot,
                                                    source_kind=source_kind,
                                                    provenance=provenance, by=by))

    def data_voice_profile(self, type_id: str, sid: str, by: str | None = None) -> dict:
        return self._data_op(lambda: data_voice_profile(self.b.store, type_id, sid, by=by))

    def data_voice_confirm(self, type_id: str, sid: str, by: str | None = None) -> dict:
        return self._data_op(lambda: data_voice_confirm(self.b.store, type_id, sid, by=by))

    def data_voice_recast(self, type_id: str, sid: str, detail: object,
                          by: str | None = None) -> dict:
        return self._data_op(lambda: data_voice_recast(self.b.store, type_id, sid, detail, by=by))

    def data_voice_rule_add(self, type_id: str, sid: str, rule: dict, by: str | None = None) -> dict:
        return self._data_op(lambda: data_voice_rule_add(self.b.store, type_id, sid, rule, by=by))

    def data_voice_rule_remove(self, type_id: str, sid: str, number: object,
                               by: str | None = None) -> dict:
        return self._data_op(lambda: data_voice_rule_remove(self.b.store, type_id, sid, number, by=by))

    def data_body_read(self, type_id: str, sid: str, step: str, by: str | None = None) -> dict:
        return self._data_op(lambda: data_build_sprite_read(self.b.store, type_id, sid, step, by=by))

    def data_send(self, subject_ids: list, areas: list | None = None,
                  bypass_hard: bool = False) -> list:
        return self._data_op(lambda: self.b.store.send(subject_ids, areas,
                                                       bypass_hard=bypass_hard))

    def data_write_export(self) -> tuple:
        return self._data_op(lambda: data_write_export(self.b.store))

    def data_write_dataset(self, out: object = None, name: str | None = None,
                           resolution: int = 1024, trigger: str | None = None,
                           no_trigger: bool = False, source: str = "pictures",
                           subject: tuple | None = None, kohya: bool = False,
                           repeats: object = None) -> tuple:
        from pathlib import Path
        return self._data_op(lambda: data_write_dataset(
            self.b.store, Path(out) if out else None, name=name, resolution=resolution,
            trigger=trigger, no_trigger=no_trigger, source=source, subject=subject,
            kohya=kohya, repeats=repeats))

    def data_register_lora(self, type_id: str, sid: str, run: object,
                           strength: object = None, by: str | None = None) -> dict:
        from pathlib import Path
        return self._data_op(lambda: data_register_lora(self.b.store, type_id, sid,
                                                         Path(run), strength=strength, by=by))

    def data_export_subject(self, type_id: str, sid: str, out: object = None) -> tuple:
        from pathlib import Path
        return self._data_op(lambda: data_export_subject(
            self.b.store, type_id, sid, Path(out) if out else None))

    def data_import_subject(self, bundle: object) -> dict:
        from pathlib import Path
        return self._data_op(lambda: data_import_subject(self.b.store, Path(bundle)))

    def info(self, q: dict, body: dict) -> dict:
        busy = self.jobs.busy_gpu()
        # live_push: the serving shell's capability, not the project's — the
        # shell sets the attribute when it builds its Api (#755); a
        # surface that never builds one (the static demo) answers False
        # and the page keeps polling there. Pinned in ShellContract.
        # substrate: this process's own stamp, like live_push the
        # shell's fact rather than the project's (issue #843) — the
        # startup checkout/interpreter/version, the checkout as it
        # stands now, and the divergence named when the two differ.
        return {**self.b.info(), "busy": busy.row() if busy else None,
                "live_push": bool(getattr(self, "live_push", False)),
                "substrate": self.substrate.view()}

    def watcher(self) -> dict | None:
        """The smoke watcher's live state (what it is running or reviewing
        right now, or that it is waiting), or None when no watcher is
        running — the same read the Smoke page's payload carries. The live
        push channel (#755) sends this; it is a method rather than a route
        because the polling API has no watcher-only surface to mirror."""
        return self.b._watcher_state()

    def comfy(self, q: dict, body: dict) -> dict:
        """The header ticker's read: the backend's word on the server's queue,
        plus what this studio's own running GPU job is doing, when there is
        one — the queue alone cannot name it — plus the smoke watcher's
        present work, when a watch is running: the watcher reviews through
        the VL reviewer, not the generation server, so a queue-only read
        called the studio idle through every watcher pass (issue #888)."""
        status = dict(self.b.comfy_status())
        busy = self.jobs.busy_gpu()
        if busy is not None:
            status["doing"] = flow.action_labels().get(busy.cmd, busy.cmd)
            # When the named work started, so the ticker's popout can
            # say how long it has been running — a fact, not a label
            # (issue #654).
            status["doing_since"] = busy.created
        watch = self.b._watcher_state()
        if watch is not None:
            status["watcher"] = _ticker_watcher(watch)
        return {"comfy": status}

    def job(self, q: dict, body: dict, jid: str) -> dict:
        job = self.jobs.get(jid)
        if job is None:
            raise ApiError(404, "no such job")
        try:
            since = int(q.get("since") or 0)
        except ValueError:
            since = 0
        view = self._asks(job.view(since))
        # Finished jobs only: the page polls a running job every second, and the
        # pictures come from the files on disk, so there is nothing to show yet.
        if job.status not in ACTIVE:
            view["pictures"] = self.b.job_pictures(job)
        return view

    # ---- "Did that work?" ----------------------------------------------------------
    # The finished job states that carry a result worth asking about — a
    # subset of core.jobs.STATUSES (cancelled and lost jobs are never asked
    # about), pinned to that vocabulary by a guard test.
    ASK_STATUSES = ("done", "failed", "error")

    def _asks(self, view: dict) -> dict:
        """ask: the page should offer "Did that work?" (finished, not answered, something it ran is not Working yet)."""
        about = view.get("ask_about") or {}
        ask = False
        if view.get("status") in self.ASK_STATUSES and not view.get("answer") and about:
            marks = self.b.marks()
            ask = any(self.b.status.state(scope, key, marks) != "working"
                      for scope, key in (("actions", about.get("action")), ("workflows", about.get("workflow"))) if key)
        view["ask"] = ask
        return view

    def worked(self, q: dict, body: dict, jid: str) -> dict:
        job = self.jobs.get(jid)
        if job is None:
            raise ApiError(404, "no such job")
        if job.status not in self.ASK_STATUSES:
            raise ApiError(409, "Ask again when the job has finished.")
        state = body.get("state")
        if state not in ("working", "broken", "skip"):
            raise ApiError(400, "state is working, broken or skip")
        note = str(body.get("note") or "").strip()
        about = job.ask_about or {}
        which = body.get("marks") or ["action", "workflow"]
        if state != "skip":
            for part, scope in (("action", "actions"), ("workflow", "workflows")):
                if part in which and about.get(part):
                    self.b.set_mark({"scope": scope, "key": about[part], "state": state, "note": note or None, "by": body.get("by") or who()})
        job.answer = {"state": state, "at": now_minute(), **({"note": note} if note else {})}
        self.jobs.save()
        return self._asks(job.row())

    def job_seen(self, q: dict, body: dict, jid: str) -> dict:
        """She looked at this job — the Jobs list rendered it, or its
        own screen opened (issue #1903). The stamp is the header's
        finished-dot derivation: a finished job counts as waiting
        for her verdict until a seen stamp stands at or after its
        finish, so a look while the job still runs is recorded
        without spending the dot — the outcome was not there to be
        seen yet. Mirrors the feedback family's seen act."""
        job = self.jobs.get(jid)
        if job is None:
            raise ApiError(404, "no such job")
        job.seen = time.time()
        self.jobs.save()
        return self._asks(job.row())

    def cancel_job(self, q: dict, body: dict, jid: str) -> dict:
        job = self.jobs.get(jid)
        if job is None:
            raise ApiError(404, "no such job")
        if job.status not in ACTIVE:
            return self._asks(job.row())
        self.b.cancel(job)
        if self.jobs.owns(jid):
            job.emit("log", "cancel requested")
        else:
            # The run lives in another process (the studio server's, or
            # another MCP session's): the flag on this process's copy stops
            # nothing there. The registry relays the ask as the request file
            # the owning process absorbs on its tick.
            self.jobs.request_cancel(jid)
        return self._asks(job.row())

    def show(self, sid: str) -> dict:
        busy = {j.step: j.id for j in self.jobs.jobs.values() if j.subject == sid and j.step and j.status in ACTIVE}
        return self.b.show(sid, busy)

    def start_job(self, q: dict, body: dict) -> dict:
        cmd = str(body.get("cmd") or "")
        sid = body.get("subject") or None
        args = body.get("args") or {}
        if not isinstance(args, dict):
            raise ApiError(400, "args must be an object")
        if cmd not in self.b.commands:
            raise ApiError(400, f"unknown command {cmd}")
        if self.b.game.protected(sid, cmd):
            raise ApiError(403, f"{flow.action_labels().get(cmd, cmd)} does not run on this subject from the studio.")
        step = self.b.check_step_job(cmd, sid, body.get("step"), args) if sid else None
        if sid and step:
            args = self.b.step_args(sid, step, args)
        self.b.precheck(cmd, sid, args)
        if not sid and not self.b.simulated and not self.b.commands[cmd].get("wired"):
            raise NotWired(f"action:{cmd}", f"{flow.action_labels().get(cmd, cmd)} is not set up yet.")
        adjusted = self.b.check_overrides(cmd, sid, step) if sid and step else {}
        if cmd == "export":
            self.b.export_check(sid, args)
        if sid and cmd in SOFT_CMDS:
            soft = self.b.show(sid)["subject"]["dirty"]["soft"]
            if soft and not body.get("ack_soft"):
                raise ApiError(409, "Something earlier changed. Check these pictures still fit before making more.", soft=soft)
            if soft:
                self.b.clear_soft(sid)
        inner = self.b.body_for(cmd, sid, args)
        spec = self.b.commands[cmd]
        family = None

        def run(job: Job) -> dict:
            try:
                if adjusted:
                    keys = [k for k in ("prompt", "negative") if adjusted.get(k)] + sorted((adjusted.get("settings") or {}).keys())
                    job.emit("log", "Using your adjusted settings: " + ", ".join(keys))
                result = inner(job)
                if adjusted and isinstance(result, dict):
                    result["adjusted"] = adjusted
                return result
            finally:
                if family:
                    self.b.give_model(job.id)

        with self._start_lock:
            busy = self.jobs.busy_gpu()
            if spec["gpu"] and busy is not None:
                raise ApiError(409, f"{flow.action_labels().get(busy.cmd, busy.cmd)} is running. One model job runs at a time; try again when it finishes.", busy=busy.row())
            job = Job(cmd, sid, args, gpu=spec["gpu"], simulated=self.b.simulated)
            job.step = step
            job.ask_about = self.b.ask_about(cmd, sid, step)
            family = self.b.take_model(cmd, job.id, args)
            try:
                job = self.jobs.start(job, run)
            except GpuBusy as exc:
                if family:
                    self.b.give_model(job.id)
                busy = exc.job
                raise ApiError(409, f"{flow.action_labels().get(busy.cmd, busy.cmd)} is running. One model job runs at a time; try again when it finishes.", busy=busy.row()) from exc
            except Exception:
                if family:
                    self.b.give_model(job.id)
                raise
        return self._asks(job.row())
