extends Node2D

## The DepthDriver trial scene: DepthDriver content running inside
## a game that was not built around DepthDriver.
##
## Left: the subject stage — every subject in the trial game's
## export, one at a time, at its exported draw scale, with its
## record data (Prev / Next to cycle). Right: the paperdoll — the
## trial hero wearing the trial pieces, assembled live from the
## export plus the choices in trial.json.
##
## Everything the scene reads lives in this folder: the trial game
## (game/), its export (game/depthdriver/export) and the art laid
## out from it (art/). Change the trial game in the studio, re-run
## `dd godot trial --into <this project>`, and run this scene again
## to see the change here. Delete the folder and the trial is gone.

var _loader := DDExportLoader.new()
var _data: Dictionary = {}
var _order: Array = []
var _index := 0
var _stage: DDSubjectStage
var _subject_label: Label
var _log: Label


func _ready() -> void:
	var here := (get_script() as Script).resource_path.get_base_dir()
	_data = _loader.load_export(here.path_join("game/depthdriver/export"), here.path_join("art"))
	_order = _data.get("order", [])

	_stage = DDSubjectStage.new()
	_stage.position = Vector2(24, 120)
	add_child(_stage)
	var doll := DDPaperdoll.new()
	doll.position = Vector2(420, 120)
	add_child(doll)

	var layer := CanvasLayer.new()
	add_child(layer)
	var ui := VBoxContainer.new()
	ui.set_anchors_preset(Control.PRESET_FULL_RECT)
	ui.add_theme_constant_override("margin_left", 12)
	layer.add_child(ui)
	var title := Label.new()
	title.text = "DepthDriver trial — subjects from the trial game, in your project"
	ui.add_child(title)
	var row := HBoxContainer.new()
	ui.add_child(row)
	var prev := Button.new()
	prev.text = "Prev"
	prev.pressed.connect(_cycle.bind(-1))
	row.add_child(prev)
	var next := Button.new()
	next.text = "Next"
	next.pressed.connect(_cycle.bind(1))
	row.add_child(next)
	_subject_label = Label.new()
	row.add_child(_subject_label)
	_log = Label.new()
	ui.add_child(_log)

	var lines: Array[String] = []
	for problem in _data.get("problems", []):
		lines.append("Export problem: " + str(problem))
	for gap in _data.get("incomplete", []):
		lines.append("Export gap: " + str(gap))

	var trial := _read_json(here.path_join("trial.json"))
	if not trial.is_empty():
		var record := {"schema": "dd.testbed-record/1",
				"base": str(trial.get("hero", "")),
				"choices": trial.get("choices", {}), "tunables": {}}
		var problems := doll.apply(_loader, _data, record)
		for problem in problems:
			lines.append("Paperdoll problem: " + problem)
		if problems.is_empty():
			var worn: Array[String] = []
			for layer_row in doll.describe().get("layers", []):
				worn.append(str(layer_row.get("slot", "")))
			lines.append("Paperdoll: the hero wears " + ", ".join(worn) + " (right).")
	_log.text = "\n".join(lines)
	_show_current()


func _cycle(step: int) -> void:
	if _order.is_empty():
		return
	_index = (_index + step) % _order.size()
	_show_current()


func _show_current() -> void:
	if _order.is_empty():
		_subject_label.text = "The trial export has no subjects."
		return
	var subject_id := str(_order[_index])
	var problems := _stage.show_subject(_loader, _data, subject_id)
	var doc := _stage.current()
	var text := "%s (%s) — draw scale %s" % [str(doc.get("name", subject_id)),
			str(doc.get("type", "")), str(doc.get("draw_scale", 1))]
	var stats: Dictionary = doc.get("stats", {})
	if not stats.is_empty():
		var parts: Array[String] = []
		for key in stats:
			parts.append("%s %s" % [key, str(stats[key])])
		text += " — " + ", ".join(parts)
	_subject_label.text = text
	if not problems.is_empty():
		_log.text = "\n".join(problems)


func _read_json(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		return {}
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	return parsed if parsed is Dictionary else {}
