// The Build surface (issue #760; rebuild design §7.7): "what needs
// doing?" The first element is the answer — the readiness line, the
// page's verdict, and the only place its counts live (§7.7.1). Below
// it, one list, worst first; a section exists only when it has rows,
// and its heading never repeats a count. Every row goes to the work
// itself: a broken or noted thing expands in place to its notes, an
// unmarked setup is listed by name and kind and links to Model
// setups, a missing action or recipe expands in place with the
// deepest doors the studio has (open the step; open the recipe), and
// a row that can do nothing wears plain text, not a card (§7.7.4).
// One vocabulary end to end: the readiness line's words are the
// sections' words.

import { useMemo, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { PinRequired } from "../api";
import { useToast } from "../shell/toast";
import {
  fetchBuild, fetchInfoFull, fetchRecipe, fetchSubjects, firstClause,
  kindWord, saveRecipe, type BuildPayload, type BuildRow, type BuildSection,
  type InfoPayload, type RecipePayload, type SubjectRow,
} from "./build-api";

const SETUPS_PATH = "/setups";
const subjectPath = (id: string) => `/subject/${id}`;

// ---- the readiness line (§7.7.1) ------------------------------------------------
// The setups population on one denominator, then what needs doing in
// worst-first order, zero broken said as words. Its words are the
// sections' words — and no heading below ever repeats one of these
// numbers.
function readinessLine(b: BuildPayload, recipeCount: number, simulated: boolean) {
  const c = b.counts;
  const total = c.working + c.broken + c.unmarked + c.missing;
  const parts = [`${c.working} of ${total} setups marked working`];
  if (c.broken) parts.push(`${c.broken} broken`);
  if (c.unmarked) parts.push(`${c.unmarked} not marked yet`);
  if (c.missing) parts.push(`${c.missing} workflow${c.missing === 1 ? "" : "s"} missing`);
  if (recipeCount)
    parts.push(`${recipeCount} action${recipeCount === 1 ? "" : "s"} missing recipes`);
  if (c.unwired) parts.push(`${c.unwired} action${c.unwired === 1 ? "" : "s"} not set up`);
  if (!c.broken) parts.push("nothing broken");
  return (
    <p className="t-display">
      {parts.join(" · ")}.
      {simulated ? (
        <span className="t-micro ml-3 rounded-badge bg-warn/15 px-2 py-1 align-middle text-warn">
          Practice
        </span>
      ) : null}
    </p>
  );
}

// ---- the step door ---------------------------------------------------------------
// A subject of this type, when one exists, so "open the step" lands on
// the subject page the integrator routes ("/subject/$subjectId");
// otherwise there is no door — the where-words on the row name the
// step, and the row does not pretend otherwise.
function StepDoor({ typeId, subjects }: { typeId: string; subjects: SubjectRow[] }) {
  const s = subjects.find((x) => x.type === typeId);
  if (!s) return null;
  return (
    <Link
      to={subjectPath(s.id)}
      className="flex min-h-[var(--tap)] items-center justify-center rounded-ctl border border-line bg-panel-2 px-3 font-semibold text-ink no-underline"
    >
      Open the step
    </Link>
  );
}

// ---- the recipe panel (§7.7.4's "open the recipe") --------------------------------
// One panel, opened from a missing-recipe row, standing as a sheet
// at the page level (the legacy studio's recipeSheet form): a create
// takes the row off the list the moment it lands, and a panel living
// in the row dies with it in the instant of success — the sheet
// survives the row's departure and redraws itself with the created
// recipe, while the list stays truthful underneath. The top half is the
// viewer: the recipe's contents in plain words — the words it fills
// the run form with, the avoid-list, its own model pick, and the
// parts the panel does not edit named as counts, never hidden. Below
// it, the editor: the recipe file itself as YAML, saved through the
// backend's recipe loading — a save the loader would refuse comes
// back with the reasons in words, in place, and nothing is written.
// A step with no recipe yet gets the same panel: the viewer says so,
// and the editor starts from a starter recipe, so saving creates the
// file the row is missing.
function Sheet({ title, children, onClose }: { title: string; children: ReactNode; onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center sm:items-center" role="dialog" aria-modal="true" aria-label={title}>
      <button type="button" aria-label="Close" className="absolute inset-0 cursor-pointer border-0 bg-black/60" onClick={onClose} />
      <div className="relative max-h-[88vh] w-full max-w-[520px] overflow-y-auto rounded-sheet bg-panel p-4 shadow-sheet">
        <p className="t-title my-1">{title}</p>
        {children}
      </div>
    </div>
  );
}

function recipeStarter(r: RecipePayload): string {
  const labels = r.actions.map((a) => a.label).join(", ");
  return (
    "# The default recipe for this step. The style lock goes in front of the words.\n" +
    "schema: dd.recipe/1\n" +
    "role: isolated\n" +
    'prompt: ""\n' +
    'negative: ""\n' +
    "model: null\n" +
    (labels
      ? `# This step's actions: ${labels}. The words above are what they run with.\n`
      : "")
  );
}

function RecipePanel({ typeId, stepId, onSaved }: { typeId: string; stepId: string; onSaved: () => void }) {
  const { show } = useToast();
  const recipeQuery = useQuery({
    queryKey: ["recipe", typeId, stepId],
    queryFn: () => fetchRecipe(typeId, stepId),
  });
  const [draft, setDraft] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const r = recipeQuery.data;

  if (recipeQuery.isPending) return <p className="t-small text-ink-2">Loading the recipe…</p>;
  if (!r) return <p className="t-small text-ink-2">The recipe could not be read.</p>;

  const facts: string[] = [];
  if (r.exists) {
    if (r.role) facts.push(`Made as: ${r.role}`);
    facts.push(r.model ? `Its own model: ${r.model}` : "Model: the step's usual setup");
    if (r.ops) facts.push(`${r.ops} picture step${r.ops === 1 ? "" : "s"} run on what it makes`);
    if (r.views && r.views.length) facts.push(`Matched views: ${r.views.join(", ")}`);
    if (r.prepare)
      facts.push(`${r.prepare} review view${r.prepare === 1 ? "" : "s"} prepared before a check`);
    if (r.sheet) facts.push("Makes a turnaround sheet");
  }
  const text = draft ?? (r.exists ? r.text ?? "" : recipeStarter(r));

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      const out = await saveRecipe(typeId, stepId, text);
      setDraft(out.text);
      show(r.exists ? "Recipe saved." : "Recipe created.", "done");
      void recipeQuery.refetch();
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "That did not work.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex flex-col gap-3">
      <p className="t-small text-ink-2">
        {r.type_label} › {r.step_label}
      </p>
      {r.simulated ? (
        <p className="t-small text-ink-2">
          Practice mode — saves stay in practice; the project's real recipe files are not touched.
        </p>
      ) : null}
      {r.exists ? (
        <>
          <div>
            <p className="t-micro text-ink-2">The words it fills the run form with</p>
            <p className="t-body mt-1">{r.prompt || "No words yet."}</p>
          </div>
          {r.negative ? (
            <div>
              <p className="t-micro text-ink-2">Words to avoid</p>
              <p className="t-body mt-1">{r.negative}</p>
            </div>
          ) : null}
          {facts.length ? <p className="t-small text-ink-2">{facts.join(" · ")}.</p> : null}
        </>
      ) : (
        <p className="t-body">
          This step has no recipe yet.{" "}
          {r.actions.length
            ? `Its actions (${r.actions.map((a) => a.label).join(", ")}) run with the words a recipe gives them. Saving the recipe below creates it.`
            : "Saving the recipe below creates it."}
        </p>
      )}
      <label className="flex flex-col gap-2">
        <span className="t-micro text-ink-2">The recipe file (YAML)</span>
        <textarea
          className="t-small min-h-40 rounded-ctl border border-line bg-panel-2 p-3 text-ink"
          rows={14}
          spellCheck={false}
          value={text}
          onChange={(e) => setDraft(e.target.value)}
        />
      </label>
      {error ? (
        <p role="alert" className="t-small text-fail">
          {error}
        </p>
      ) : null}
      <button
        type="button"
        disabled={saving}
        onClick={() => void save()}
        className="flex min-h-[var(--tap)] items-center justify-center rounded-ctl bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-4 font-bold text-primary-foreground disabled:opacity-50"
      >
        {r.exists ? "Save the recipe" : "Create the recipe"}
      </button>
    </div>
  );
}

// ---- rows ---------------------------------------------------------------------------

function FoldShell({
  title, sub, children, tone,
}: {
  title: string;
  sub?: string;
  tone?: "fail";
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <div className="rounded-card border border-line bg-panel shadow-card">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex min-h-[var(--tap)] w-full items-center gap-3 px-3 py-2 text-left"
      >
        <span className="min-w-0 flex-1">
          <span className={`t-body block font-semibold ${tone === "fail" ? "text-fail" : ""}`}>
            {title}
          </span>
          {sub ? <span className="t-small block text-ink-2">{sub}</span> : null}
        </span>
        <span aria-hidden="true" className="text-ink-2">{open ? "▾" : "▸"}</span>
      </button>
      {open ? <div className="flex flex-col gap-3 px-3 pb-3">{children}</div> : null}
    </div>
  );
}

// A broken or noted row: the row expands to the notes that are the
// reason it is on this page. Marking itself lives on Verify; this
// page shows the plan, it does not grow a second ritual.
function MarkedRow({ row, info }: { row: BuildRow; info: InfoPayload | undefined }) {
  const setup = row.scope === "workflows" && row.key ? info?.registry.setups[row.key] : undefined;
  const sub =
    row.kind === "workflow"
      ? [setup?.models, row.picked ? "this project uses it" : null, row.port ? "comes later" : null]
          .filter(Boolean)
          .join(" — ")
      : row.kind === "action"
        ? "An action on a step"
        : "";
  const broken = row.state === "broken";
  return (
    <FoldShell title={firstClause(row.label)} sub={sub || undefined} tone={broken ? "fail" : undefined}>
      {broken ? (
        <p className="t-small">
          <span className="t-micro rounded-badge bg-fail/15 px-2 py-1 text-fail">Broken</span>
        </p>
      ) : null}
      {row.notes && row.notes.length ? (
        <ul className="flex flex-col gap-2">
          {row.notes.slice(-3).map((n, i) => (
            <li key={i} className="t-small">
              {n.text}
              {n.by ? <span className="text-ink-2"> — {n.by}</span> : null}
            </li>
          ))}
        </ul>
      ) : (
        <p className="t-small text-ink-2">No notes on this one.</p>
      )}
    </FoldShell>
  );
}

// A missing recipe, expanded in place (§7.7.4): what the action is,
// the step that offers it, what its default recipe means, and the
// deepest doors — open the recipe (its panel stands as the page's
// sheet, above); open the step.
function RecipeRow({ row, subjects, onOpenRecipe }: { row: BuildRow; subjects: SubjectRow[]; onOpenRecipe: (row: BuildRow) => void }) {
  return (
    <FoldShell title={row.label} sub="Needs its default recipe.">
      <p className="t-small">
        A recipe is the step's saved set of defaults: it fills the run form, so the step can run
        without anyone choosing each field. This step has none yet.
      </p>
      <div className="flex flex-wrap gap-2">
        {row.type && row.step ? (
          <button
            type="button"
            onClick={() => onOpenRecipe(row)}
            className="flex min-h-[var(--tap)] items-center justify-center rounded-ctl bg-[linear-gradient(180deg,var(--brand),var(--brand-deep))] px-3 font-bold text-primary-foreground"
          >
            Open the recipe
          </button>
        ) : null}
        {row.type ? <StepDoor typeId={row.type} subjects={subjects} /> : null}
      </div>
    </FoldShell>
  );
}

// A missing action, expanded in place (§7.7.4): what the action is,
// which steps offer it, when it arrives, and the deepest door — the
// step itself, on a subject of the type when one exists.
function UnwiredRow({ row, info, subjects }: { row: BuildRow; info: InfoPayload | undefined; subjects: SubjectRow[] }) {
  const spec = row.key ? info?.registry.actions[row.key] : undefined;
  const setupLabel = spec?.setup ? info?.registry.setups[spec.setup]?.label : null;
  const where = row.where ?? [];
  return (
    <FoldShell
      title={row.label}
      sub={`${where.length} step${where.length === 1 ? "" : "s"}${row.port ? " · comes later" : ""}`}
    >
      {spec?.inputs || setupLabel ? (
        <p className="t-small">
          {spec?.inputs ? `It takes: ${spec.inputs}.` : null}
          {setupLabel ? ` When it is set up, it runs on ${setupLabel}.` : null}
        </p>
      ) : null}
      <p className="t-small text-ink-2">
        {row.port ? `It arrives in ${row.port}.` : "It is not scheduled yet."}
      </p>
      <div className="flex flex-col gap-2">
        {where.map((w, i) => {
          const ids = row.where_ids?.[i];
          return (
            <div key={i} className="flex min-h-[var(--tap)] items-center justify-between gap-3">
              <span className="t-small">{w}</span>
              {ids ? <StepDoor typeId={ids[0]} subjects={subjects} /> : null}
            </div>
          );
        })}
      </div>
    </FoldShell>
  );
}

// A step's notes, expanded in place.
function StepNotesRow({ row }: { row: BuildRow }) {
  return (
    <FoldShell title={row.label}>
      <ul className="flex flex-col gap-2">
        {(row.notes ?? []).map((n, i) => (
          <li key={i} className="t-small">{n.text}</li>
        ))}
      </ul>
    </FoldShell>
  );
}

// An open spec item: title and first sentence on the row, the rest
// behind a fold whose summary says what opening it gives.
function ItemRow({ row }: { row: BuildRow }) {
  const full = row.text || "";
  const cut = full.indexOf(". ");
  const lead = cut > 0 ? full.slice(0, cut + 1) : full;
  return (
    <div className="px-3 py-2">
      <p className="t-body font-semibold">{row.label}</p>
      {lead ? <p className="t-small mt-1">{lead}</p> : null}
      {full && lead !== full ? (
        <FoldShell title="The rest of the ask">
          <p className="t-small">{full}</p>
        </FoldShell>
      ) : null}
      {row.port ? <p className="t-small mt-1 text-ink-2">Comes later</p> : null}
    </div>
  );
}

// Seams and open questions: the project's own work, stated plainly — no
// studio destination exists for them, so the row wears plain text.
function PlainRow({ row }: { row: BuildRow }) {
  return (
    <div className="px-3 py-2">
      <p className="t-body font-semibold">{row.label}</p>
      {row.text ? <p className="t-small mt-1">{row.text}</p> : null}
      {row.kind === "brick" && row.missing?.length ? (
        <p className="t-small mt-1">{row.missing.join("; ")}</p>
      ) : null}
      {row.port ? <p className="t-small mt-1 text-ink-2">Comes later</p> : null}
    </div>
  );
}

function BuildRowView({
  row, info, subjects, onChange, onOpenRecipe,
}: {
  row: BuildRow;
  info: InfoPayload | undefined;
  subjects: SubjectRow[];
  onChange: () => void;
  onOpenRecipe: (row: BuildRow) => void;
}) {
  if (row.kind === "recipe") return <RecipeRow row={row} subjects={subjects} onOpenRecipe={onOpenRecipe} />;
  if (row.kind === "unwired") return <UnwiredRow row={row} info={info} subjects={subjects} />;
  if (row.kind === "step") return <StepNotesRow row={row} />;
  if (row.kind === "item") return <ItemRow row={row} />;
  if (row.kind === "workflow" || row.kind === "action" || row.kind === "kind" || row.kind === "instance")
    return <MarkedRow row={row} info={info} />;
  return <PlainRow row={row} />;
}

// One section's rows under their hardware subgroups — the same split
// as the Build list ("No hardware needed" first, then "Needs a GPU /
// ComfyUI"). The subgroup headings only render when a section
// actually mixes both kinds, and they never carry a count.
function SectionRows({
  section, info, subjects, onChange, onOpenRecipe, renderRow,
}: {
  section: BuildSection;
  info: InfoPayload | undefined;
  subjects: SubjectRow[];
  onChange: () => void;
  onOpenRecipe: (row: BuildRow) => void;
  renderRow?: (row: BuildRow) => ReactNode;
}) {
  const groups = section.groups && section.groups.length ? section.groups : [{ title: "", needs: "", rows: section.rows }];
  const split = groups.length > 1;
  const render = renderRow ?? ((row: BuildRow) => (
    <BuildRowView row={row} info={info} subjects={subjects} onChange={onChange} onOpenRecipe={onOpenRecipe} />
  ));
  return (
    <div className="flex flex-col gap-4">
      {groups.map((g, gi) => (
        <div key={gi} className="flex flex-col gap-2">
          {split && g.title ? <h4 className="t-title">{g.title}</h4> : null}
          {g.rows.map((r, ri) => (
            <div key={`${r.kind}-${r.key ?? r.label}-${ri}`}>{render(r)}</div>
          ))}
        </div>
      ))}
    </div>
  );
}

// Unmarked setups are listed here by name and kind (§7.7.2 — the plan
// is shown, not handed off); the row itself is the door to Model
// setups, where the setup and its pick live.
function UnmarkedRows({
  section, info,
}: {
  section: BuildSection;
  info: InfoPayload | undefined;
}) {
  const groups = section.groups && section.groups.length ? section.groups : [{ title: "", needs: "", rows: section.rows }];
  const split = groups.length > 1;
  return (
    <div className="flex flex-col gap-4">
      {groups.map((g, gi) => (
        <div key={gi} className="flex flex-col gap-2">
          {split && g.title ? <h4 className="t-title">{g.title}</h4> : null}
          {g.rows.map((r) => {
            const kw = kindWord(info?.registry.setups[r.key ?? ""]?.kind ?? "");
            return (
              <Link
                key={r.key ?? r.label}
                to={SETUPS_PATH}
                className="flex min-h-[var(--tap)] items-center gap-3 rounded-card border border-line bg-panel px-3 py-2 text-ink no-underline shadow-card"
              >
                <span className="min-w-0 flex-1">
                  <span className="t-body block font-semibold">{firstClause(r.label)}</span>
                  <span className="t-small block text-ink-2">
                    {kw}
                    {r.picked ? " · this project uses it" : ""}
                  </span>
                </span>
                <span className="t-small text-ink-2">Model setups</span>
              </Link>
            );
          })}
        </div>
      ))}
    </div>
  );
}

function BuildGroup({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-6">
      <h3 className="t-title mb-3">{title}</h3>
      {children}
    </section>
  );
}

// ---- the page ------------------------------------------------------------------------

export function Build() {
  const queryClient = useQueryClient();
  const buildQuery = useQuery({ queryKey: ["build"], queryFn: fetchBuild, refetchInterval: 30000 });
  const infoQuery = useQuery({ queryKey: ["info"], queryFn: fetchInfoFull, retry: false });
  const subjectsQuery = useQuery({ queryKey: ["subjects"], queryFn: fetchSubjects, retry: false });
  const data = buildQuery.data;
  const info = infoQuery.data;
  const subjects = useMemo(() => subjectsQuery.data ?? [], [subjectsQuery.data]);
  const onChange = () => void queryClient.invalidateQueries({ queryKey: ["build"] });
  // The recipe panel's sheet stands at the page level (see the
  // panel's own note): which row's recipe stands open, if any.
  const [recipeFor, setRecipeFor] = useState<BuildRow | null>(null);

  if (buildQuery.isPending || (buildQuery.error instanceof PinRequired && !data)) {
    return <p className="t-body text-ink-2">Loading the build page…</p>;
  }
  if (!data) {
    return (
      <div className="flex flex-col gap-3">
        <p className="t-body">The build page could not be read.</p>
        <button
          type="button"
          className="flex min-h-[var(--tap)] items-center justify-center rounded-ctl border border-line bg-panel-2 px-4 font-semibold"
          onClick={() => void buildQuery.refetch()}
        >
          Try again
        </button>
      </div>
    );
  }

  const secs = Object.fromEntries(data.sections.map((s) => [s.id, s]));
  const sec = (id: string): BuildSection =>
    secs[id] ?? { id, title: "", about: "", rows: [], groups: [] };
  const unwiredRows = sec("unwired").rows;
  const recipes = unwiredRows.filter((r) => r.kind === "recipe");
  const missingActions = unwiredRows.filter((r) => r.kind === "unwired");

  const groups: ReactNode[] = [];
  const add = (key: string, title: string, rows: BuildRow[], body: ReactNode) => {
    if (rows.length) groups.push(<BuildGroup key={key} title={title}>{body}</BuildGroup>);
  };
  add("broken", "Broken", sec("broken").rows,
    <SectionRows section={sec("broken")} info={info} subjects={subjects} onChange={onChange} onOpenRecipe={setRecipeFor} />);
  add("recipes", "Missing recipes", recipes,
    <div className="flex flex-col gap-2">
      {recipes.map((r, i) => (
        <RecipeRow key={`${r.type}-${r.step}-${i}`} row={r} subjects={subjects} onOpenRecipe={setRecipeFor} />
      ))}
    </div>);
  add("unmarked", "Not marked yet", sec("unmarked").rows,
    <UnmarkedRows section={sec("unmarked")} info={info} />);
  add("unwired", "Missing actions", missingActions,
    <div className="flex flex-col gap-2">
      {missingActions.map((r) => (
        <UnwiredRow key={r.key ?? r.label} row={r} info={info} subjects={subjects} />
      ))}
    </div>);
  add("missing", "Missing workflows", sec("missing").rows,
    <SectionRows section={sec("missing")} info={info} subjects={subjects} onChange={onChange} onOpenRecipe={setRecipeFor} />);
  add("bricks", "Bricks not set up", sec("bricks").rows,
    <SectionRows section={sec("bricks")} info={info} subjects={subjects} onChange={onChange} onOpenRecipe={setRecipeFor} />);
  add("seams", "Project seams", sec("seams").rows,
    <SectionRows section={sec("seams")} info={info} subjects={subjects} onChange={onChange} onOpenRecipe={setRecipeFor} />);
  add("decide", "Still to decide", sec("decide").rows,
    <SectionRows section={sec("decide")} info={info} subjects={subjects} onChange={onChange} onOpenRecipe={setRecipeFor} />);
  add("notes", "Notes", sec("notes").rows,
    <SectionRows section={sec("notes")} info={info} subjects={subjects} onChange={onChange} onOpenRecipe={setRecipeFor} />);

  return (
    <div>
      {readinessLine(data, recipes.length, !!info?.simulated)}
      {groups.length ? groups : <p className="t-title mt-4">Nothing outstanding.</p>}
      {recipeFor?.type && recipeFor?.step ? (
        <Sheet title="The recipe" onClose={() => setRecipeFor(null)}>
          <RecipePanel typeId={recipeFor.type} stepId={recipeFor.step} onSaved={onChange} />
        </Sheet>
      ) : null}
    </div>
  );
}
