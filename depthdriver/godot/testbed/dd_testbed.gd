extends Node2D

## The DepthDriver Godot testbed: an interactive scene for
## exercising how DepthDriver content is implemented in-game.
##
## Left: the subject stage — pick any exported subject and see it
## at its exported draw scale, with its record data. Right: the
## paperdoll — the sample record assembled live; cycle each slot's
## variant and watch only that layer change; save the record and
## load it back to watch the identical assembly re-derive.
##
## By default it opens the bundled sample export. Point it at a
## real export with user arguments after "--":
##   godot --path <project> res://dd_testbed/testbed.tscn -- \
##       --dd-export res://depthdriver/export --dd-art res://art
## A real run also wants a record for the paperdoll's base subject;
## --dd-record <path> names it (the bundled sample record otherwise).

const RECORD_SAVE_PATH := "user://dd-testbed-record.json"

var _loader := DDExportLoader.new()
var _data: Dictionary = {}
var _record: Dictionary = {}
var _stage: DDSubjectStage
var _doll: DDPaperdoll
var _log: Label
var _doll_readout: Label


func _ready() -> void:
	var here := (get_script() as Script).resource_path.get_base_dir()
	var args := _user_args()
	var export_dir := str(args.get("dd-export", here.path_join("sample/export")))
	var art_dir := str(args.get("dd-art", here.path_join("sample/art")))
	_data = _loader.load_export(export_dir, art_dir)
	_record = _read_record(str(args.get("dd-record", here.path_join("sample/record.json"))))

	_stage = DDSubjectStage.new()
	_stage.position = Vector2(24, 120)
	add_child(_stage)
	_doll = DDPaperdoll.new()
	_doll.position = Vector2(420, 120)
	add_child(_doll)

	var layer := CanvasLayer.new()
	add_child(layer)
	var ui := VBoxContainer.new()
	ui.set_anchors_preset(Control.PRESET_FULL_RECT)
	ui.add_theme_constant_override("margin_left", 12)
	layer.add_child(ui)
	var title := Label.new()
	title.text = "DepthDriver testbed — export: %s" % export_dir
	ui.add_child(title)
	var subject_row := HBoxContainer.new()
	ui.add_child(subject_row)
	for sid in _data.get("order", []):
		var b := Button.new()
		b.text = str(sid)
		b.pressed.connect(_on_subject.bind(str(sid)))
		subject_row.add_child(b)
	var slot_row := HBoxContainer.new()
	ui.add_child(slot_row)
	var base: Dictionary = (_data.get("subjects", {}) as Dictionary).get(str(_record.get("base", "")), {})
	for row in base.get("paperdoll", []):
		var slot := str((row as Dictionary)["slot"])
		var b := Button.new()
		b.text = "Next " + slot
		b.pressed.connect(_on_cycle.bind(slot))
		slot_row.add_child(b)
	var record_row := HBoxContainer.new()
	ui.add_child(record_row)
	var save_b := Button.new()
	save_b.text = "Save record"
	save_b.pressed.connect(_on_save_record)
	record_row.add_child(save_b)
	var load_b := Button.new()
	load_b.text = "Load record"
	load_b.pressed.connect(_on_load_record)
	record_row.add_child(load_b)
	_doll_readout = Label.new()
	ui.add_child(_doll_readout)
	_log = Label.new()
	_log.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	ui.add_child(_log)

	for problem in _data.get("problems", []):
		_say("Problem: " + str(problem))
	for gap in _data.get("incomplete", []):
		_say("Incomplete: " + str(gap))
	for sid in _data.get("order", []):
		var doc: Dictionary = (_data.get("subjects", {}) as Dictionary).get(str(sid), {})
		if not doc.is_empty() and _loader.art_exists(_loader.subject_art_path(doc)):
			_on_subject(str(sid))
			break
	_refresh_doll()


func _on_subject(subject_id: String) -> void:
	var problems := _stage.show_subject(_loader, _data, subject_id)
	for problem in problems:
		_say("Problem: " + problem)
	if problems.is_empty():
		var doc := _stage.current()
		_say("Stage: %s (%s), draw_scale %s, stats %s" % [
			doc.get("name", subject_id), doc.get("type", ""), doc.get("draw_scale", 1),
			JSON.stringify(doc.get("stats", {}))])


func _on_cycle(slot: String) -> void:
	var candidates := _loader.layer_candidates(_data, slot)
	if candidates.size() < 2:
		_say("Slot %s has fewer than two variants in this export." % slot)
		return
	var choices: Dictionary = _record.get("choices", {})
	var now := candidates.find(str(choices.get(slot, "")))
	choices[slot] = candidates[(now + 1) % candidates.size()]
	_record["choices"] = choices
	_refresh_doll()
	_say("Slot %s now wears %s." % [slot, choices[slot]])


func _on_save_record() -> void:
	var f := FileAccess.open(RECORD_SAVE_PATH, FileAccess.WRITE)
	f.store_string(JSON.stringify(_record, "\t"))
	f.close()
	_say("Saved the record to " + RECORD_SAVE_PATH)


func _on_load_record() -> void:
	if not FileAccess.file_exists(RECORD_SAVE_PATH):
		_say("No saved record yet — save one first.")
		return
	_record = _read_record(RECORD_SAVE_PATH)
	_refresh_doll()
	_say("Loaded the saved record; the assembly re-derived from it.")


func _refresh_doll() -> void:
	var problems := _doll.apply(_loader, _data, _record)
	for problem in problems:
		_say("Problem: " + problem)
	_doll_readout.text = "Paperdoll: " + JSON.stringify(_doll.describe())


func _say(line: String) -> void:
	_log.text = (line + "\n" + _log.text).left(1200)


func _user_args() -> Dictionary:
	var out := {}
	var args := OS.get_cmdline_user_args()
	var i := 0
	while i + 1 < args.size():
		if args[i].begins_with("--dd-"):
			out[args[i].trim_prefix("--dd-")] = args[i + 1]
			i += 1
		i += 1
	return out


func _read_record(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		return {}
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	return parsed if parsed is Dictionary else {}
