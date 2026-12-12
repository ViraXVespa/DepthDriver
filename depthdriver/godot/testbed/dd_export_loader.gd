class_name DDExportLoader
extends RefCounted

## A small, portable reader for a DepthDriver export folder.
##
## The testbed's own loader: it reads the three documents of the
## export contract (DepthDriver's docs/EXPORT.md — index.json,
## data.json, and one <type>/<id>.json per exported subject) and
## reports problems in plain words instead of failing quietly.
## Corruption (a missing or malformed document, a schema string this
## reader does not speak) is kept apart from incompleteness (the
## index and data.json naming different subject sets — a gap a fresh
## data export fixes, not corruption), the same split the contract
## asks of every reader.
##
## A game with its own export reader does not need this class: the
## testbed scenes only consume the dictionaries it produces, so a
## game can feed the same shapes from its own reader instead.
##
## Art does not live in the export — the contract is data only. The
## testbed looks for a subject's art in an art folder laid out as:
##   <art>/<type>/<id>/front.png         a subject's stage picture
##   <art>/<type>/<id>/layer-<slot>.png  a paperdoll layer for a slot
## "front" is the default view; another view name reads
## <art>/<type>/<id>/<view>.png.

const INDEX_SCHEMA := "dd.export.index/1"
const SUBJECT_SCHEMA := "dd.export/1"
const DATA_SCHEMA := "dd.data-export/1"

var export_dir := ""
var art_dir := ""


## Loads and checks the whole export. Returns a dictionary:
##   ok          bool — true when there are no corruption problems
##   problems    Array[String] — corruption: do not use the export
##   incomplete  Array[String] — completeness gaps (see above)
##   subjects    Dictionary of subject id -> subject document
##   records     Dictionary of subject id -> data.json row
##   order       Array[String] — subject ids in index order
func load_export(p_export_dir: String, p_art_dir: String) -> Dictionary:
	export_dir = p_export_dir
	art_dir = p_art_dir
	var problems: Array[String] = []
	var incomplete: Array[String] = []
	var subjects := {}
	var records := {}
	var order: Array[String] = []
	var index := _read_json(export_dir.path_join("index.json"), "the export index", problems)
	if not index.is_empty():
		if str(index.get("schema", "")) != INDEX_SCHEMA:
			problems.append("The export index does not call itself %s — this testbed cannot read it." % INDEX_SCHEMA)
		for row in index.get("subjects", []):
			if not (row is Dictionary) or not row.has("id") or not row.has("type"):
				problems.append("An export index row is missing its id or type.")
				continue
			var sid := str(row["id"])
			order.append(sid)
			var doc := _read_json(
				export_dir.path_join(str(row["type"])).path_join(sid + ".json"),
				"the subject document for " + sid, problems)
			if doc.is_empty():
				continue
			if str(doc.get("schema", "")) != SUBJECT_SCHEMA:
				problems.append("%s does not call itself %s — this testbed cannot read it." % [sid, SUBJECT_SCHEMA])
			if str(doc.get("id", "")) != sid or str(doc.get("type", "")) != str(row["type"]):
				problems.append("%s: the index and its subject document disagree about its id or type." % sid)
			subjects[sid] = doc
	var data := _read_json(export_dir.path_join("data.json"), "the export data document", problems)
	if not data.is_empty():
		if str(data.get("schema", "")) != DATA_SCHEMA:
			problems.append("The export data document does not call itself %s — this testbed cannot read it." % DATA_SCHEMA)
		for row in data.get("subjects", []):
			if row is Dictionary and row.has("id"):
				records[str(row["id"])] = row
	for sid in order:
		if not records.has(sid):
			incomplete.append("%s is in the index but not in data.json — the data export was not regenerated after it." % sid)
	for sid in records.keys():
		# A record whose id the index names was exported as a subject —
		# if its document failed to load, that is corruption, already
		# named in problems, not a completeness gap a fresh data export
		# could fix. Only a record the index never names is incomplete.
		if not subjects.has(sid) and not order.has(sid):
			incomplete.append("%s is in data.json but was never exported as a subject." % sid)
	return {"ok": problems.is_empty(), "problems": problems, "incomplete": incomplete,
			"subjects": subjects, "records": records, "order": order}


func _read_json(path: String, what: String, problems: Array[String]) -> Dictionary:
	if not FileAccess.file_exists(path):
		problems.append("Missing %s (looked for %s)." % [what, path])
		return {}
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	if not (parsed is Dictionary):
		problems.append("Could not read %s as JSON (%s)." % [what, path])
		return {}
	return parsed


## The art path for one of a subject's stage pictures.
func subject_art_path(doc: Dictionary, view := "front") -> String:
	return art_dir.path_join(str(doc.get("type", ""))).path_join(str(doc.get("id", ""))).path_join(view + ".png")


## The art path for the layer a subject contributes to a slot.
func layer_art_path(doc: Dictionary, slot: String) -> String:
	return art_dir.path_join(str(doc.get("type", ""))).path_join(str(doc.get("id", ""))).path_join("layer-" + slot + ".png")


func art_exists(path: String) -> bool:
	return ResourceLoader.exists(path) or FileAccess.file_exists(path)


## Loads a texture from a project resource or a plain file path;
## returns null when neither works, so callers can fail loud.
## Checks existence first: the engine's own loaders print errors
## for a missing file, and a missing picture is a plain-words
## problem for the caller to report, not engine noise.
func load_texture(path: String) -> Texture2D:
	if not art_exists(path):
		return null
	if ResourceLoader.exists(path):
		var res: Variant = load(path)
		if res is Texture2D:
			return res
	var image := Image.load_from_file(path)
	if image == null or image.is_empty():
		return null
	return ImageTexture.create_from_image(image)


## Every exported subject whose art provides a layer for the slot,
## in index order — the variant candidates for that slot.
func layer_candidates(data: Dictionary, slot: String) -> Array[String]:
	var out: Array[String] = []
	var subjects: Dictionary = data["subjects"]
	for sid in data["order"]:
		# A row whose document failed to load is in the order and already
		# named in problems. Skipping it keeps the candidates that do
		# exist; reading it as a Dictionary aborts the call (issue #1386).
		if not subjects.has(sid):
			continue
		var doc: Dictionary = subjects[sid]
		if art_exists(layer_art_path(doc, slot)):
			out.append(str(sid))
	return out
