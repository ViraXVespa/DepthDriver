extends Node

## Headless check for the DepthDriver trial: proves the trial
## folder works inside this project without opening the editor.
##
## After the project has been imported once, run:
##   godot --headless --path <project> res://dd_trial/trial_check.tscn
## (adjust the scene path if the trial was placed under a different
## folder name). It loads the trial game's export, puts every
## subject on the stage, assembles the paperdoll from trial.json,
## prints one line per check, then TRIAL OK or TRIAL FAILED, and
## quits with that exit code. The export's cast is compared
## against the cast trial.json names (the subjects the trial was
## built with): an export missing any of them fails, however many
## it holds.

var _failures := 0


func _ready() -> void:
	var here := (get_script() as Script).resource_path.get_base_dir()
	var loader := DDExportLoader.new()
	var data := loader.load_export(here.path_join("game/depthdriver/export"), here.path_join("art"))
	_check("the loader reads the trial export", data["ok"] and (data["problems"] as Array).is_empty())
	_check("the index and data.json agree in the trial export", (data["incomplete"] as Array).is_empty())
	var order: Array = data.get("order", [])
	var trial := _read_json(here.path_join("trial.json"))
	var expected: Array = trial.get("subjects", [])
	_check("trial.json names the cast the trial was built with", not expected.is_empty())
	var missing: Array[String] = []
	for subject_id in expected:
		if not order.has(subject_id):
			missing.append(str(subject_id))
	var cast_check := "the trial export holds the whole cast"
	if not missing.is_empty():
		cast_check += " (missing: %s)" % ", ".join(missing)
	_check(cast_check, missing.is_empty())

	var stage := DDSubjectStage.new()
	add_child(stage)
	for subject_id in order:
		var problems := stage.show_subject(loader, data, str(subject_id))
		_check("the stage shows %s" % subject_id, problems.is_empty())
		_check("%s's picture really loaded" % subject_id,
				stage.describe()["texture_size"] != Vector2.ZERO)

	_check("trial.json names the hero and the paperdoll choices",
			not trial.is_empty() and trial.has("hero") and trial.has("choices"))
	if not trial.is_empty():
		var doll := DDPaperdoll.new()
		add_child(doll)
		var record := {"schema": "dd.testbed-record/1", "base": str(trial.get("hero", "")),
				"choices": trial.get("choices", {}), "tunables": {}}
		var problems := doll.apply(loader, data, record)
		_check("the paperdoll assembles without problems", problems.is_empty())
		_check("the paperdoll stacks one layer per choice",
				(doll.describe().get("layers", []) as Array).size()
				== (trial.get("choices", {}) as Dictionary).size())

	if _failures == 0:
		print("TRIAL OK")
	else:
		printerr("TRIAL FAILED: %d check(s) failed" % _failures)
	get_tree().quit(1 if _failures > 0 else 0)


func _check(check_name: String, ok: bool) -> void:
	if ok:
		print("TRIAL CHECK PASS: ", check_name)
	else:
		_failures += 1
		printerr("TRIAL CHECK FAIL: ", check_name)


func _read_json(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		return {}
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	return parsed if parsed is Dictionary else {}
