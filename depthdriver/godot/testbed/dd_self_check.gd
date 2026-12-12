extends Node

## Headless self-check for the DepthDriver Godot testbed.
##
## After the project has been imported once, run:
##   godot --headless --path <project> res://dd_testbed/self_check.tscn
## (adjust the scene path if the setup step placed the testbed in a
## different folder). It exercises the testbed's acceptance surfaces
## against the bundled sample export — loader, subject stage,
## paperdoll layer ordering, variant swapping, tunable application,
## the scale exemption, the export round-trip, and failing loud —
## prints one line per
## check, then TESTBED OK or TESTBED FAILED, and quits with that
## exit code.

var _failures := 0


func _ready() -> void:
	var here := (get_script() as Script).resource_path.get_base_dir()
	var loader := DDExportLoader.new()
	var data := loader.load_export(here.path_join("sample/export"), here.path_join("sample/art"))
	_check("the loader reads the sample export", data["ok"] and (data["problems"] as Array).is_empty())
	_check("the loader finds every sampled subject", (data["order"] as Array).size() == 7)
	_check("the index and data.json agree in the sample", (data["incomplete"] as Array).is_empty())

	# Subject stage: a subject appears, at its exported draw scale,
	# with its exported record data readable.
	var stage := DDSubjectStage.new()
	add_child(stage)
	var stage_problems := stage.show_subject(loader, data, "sample-slime")
	_check("the stage shows the slime", stage_problems.is_empty())
	_check("the stage applies the slime's draw_scale (3)", float(stage.describe()["draw_scale"]) == 3.0)
	_check("the stage reads the slime's stats (hp 3)", int((stage.current().get("stats", {}) as Dictionary).get("hp", 0)) == 3)
	var missing := stage.show_subject(loader, data, "no-such-subject")
	_check("a subject that is not in the export is a problem", not missing.is_empty())
	_check("a failed show clears the previous subject",
			stage.current().is_empty() and str(stage.describe()["art"]) == "")
	var missing_art := stage.show_subject(loader, data, "sample-slime", "no-such-view")
	_check("missing art is a problem", not missing_art.is_empty())
	_check("missing art does not keep the previous picture",
			stage.current().is_empty() and str(stage.describe()["art"]) == "")

	# Paperdoll: layer ordering and placement come from the export.
	var doll := DDPaperdoll.new()
	add_child(doll)
	var record := _read_record(here.path_join("sample/record.json"))
	var problems := doll.apply(loader, data, record)
	_check("the paperdoll assembles without problems", problems.is_empty())
	var desc := doll.describe()
	var layers: Array = desc["layers"]
	_check("the paperdoll stacks cape, hair, hat in the exported layer order",
			layers.size() == 3 and layers[0]["slot"] == "cape" and layers[1]["slot"] == "hair" and layers[2]["slot"] == "hat")
	_check("the paperdoll places the hair at its exported offset (y -4)",
			layers.size() == 3 and float(layers[1]["y"]) == -4.0)
	_check("the paperdoll applies the hero's draw_scale (2)", float(desc["draw_scale"]) == 2.0)

	# Variant swapping: changing one choice changes only that layer.
	var swapped := record.duplicate(true)
	(swapped["choices"] as Dictionary)["hair"] = "blue-hair"
	problems = doll.apply(loader, data, swapped)
	var desc2 := doll.describe()
	_check("a variant swap re-derives cleanly", problems.is_empty())
	_check("a variant swap changes only the hair layer",
			(desc2["layers"] as Array).size() == 3 and desc2["layers"][1]["subject"] == "blue-hair"
			and desc2["layers"][0] == desc["layers"][0] and desc2["layers"][2] == desc["layers"][2])

	# Tunable application: a record-level tunable wins over the export.
	var tuned := record.duplicate(true)
	tuned["tunables"] = {"draw_scale": 4}
	problems = doll.apply(loader, data, tuned)
	_check("a record tunable overrides the exported draw_scale",
			problems.is_empty() and float(doll.describe()["draw_scale"]) == 4.0)

	# The scale exemption: a subject whose export declares
	# draw_scale "exempt" has no fixed size to apply. The stage
	# draws it at natural size and names the exemption; a record
	# tunable is how a scene stages it, and still wins.
	var xdata := data.duplicate(true)
	((xdata["subjects"] as Dictionary)["sample-slime"] as Dictionary)["draw_scale"] = "exempt"
	var xstage := DDSubjectStage.new()
	add_child(xstage)
	var xproblems := xstage.show_subject(loader, xdata, "sample-slime")
	_check("an exempt subject still shows", xproblems.is_empty())
	_check("an exempt subject stages at natural size",
			float(xstage.describe()["draw_scale"]) == 1.0)
	_check("the stage names the slime's scale exemption",
			bool(xstage.describe()["scale_exempt"]))
	var xdoll := DDPaperdoll.new()
	add_child(xdoll)
	((xdata["subjects"] as Dictionary)["sample-hero"] as Dictionary)["draw_scale"] = "exempt"
	problems = xdoll.apply(loader, xdata, record)
	_check("a paperdoll on an exempt base assembles",
			problems.is_empty() and float(xdoll.describe()["draw_scale"]) == 1.0)
	_check("the paperdoll names the base's scale exemption",
			bool(xdoll.describe()["scale_exempt"]))
	problems = xdoll.apply(loader, xdata, tuned)
	_check("a record tunable still stages an exempt base at the scene's size",
			problems.is_empty() and float(xdoll.describe()["draw_scale"]) == 4.0)

	# Export round-trip: save the record, then re-derive the
	# assembly from the export plus the saved record alone.
	var saved_path := "user://dd-testbed-roundtrip.json"
	var f := FileAccess.open(saved_path, FileAccess.WRITE)
	f.store_string(JSON.stringify(record))
	f.close()
	var doll2 := DDPaperdoll.new()
	add_child(doll2)
	problems = doll2.apply(loader, data, _read_record(saved_path))
	_check("the round-trip re-derives the identical assembly",
			problems.is_empty() and doll2.describe() == desc)

	# A subject in the index whose document did not load is absent from
	# subjects. Cycling a slot must skip that id and keep the rest.
	var whole := loader.layer_candidates(data, "cape")
	var damaged := data.duplicate(true)
	(damaged["order"] as Array).insert(0, "missing-document")
	var candidates := loader.layer_candidates(damaged, "cape")
	_check("a missing subject document is skipped and the other layer candidates stay",
			candidates == whole)

	# Corruption is not incompleteness: a subject the index names whose
	# document cannot be read is named in problems only — the incomplete
	# list must not also claim it was never exported as a subject, which
	# would send the reader to fix it with a fresh data export. A data
	# row the index never names keeps that claim.
	var fix_dir := "user://dd-testbed-damaged-export"
	DirAccess.make_dir_recursive_absolute(fix_dir.path_join("thing"))
	_write_file(fix_dir.path_join("index.json"), JSON.stringify({
		"schema": "dd.export.index/1",
		"subjects": [{"id": "kept", "type": "thing"}, {"id": "broken-doc", "type": "thing"}]}))
	_write_file(fix_dir.path_join("data.json"), JSON.stringify({
		"schema": "dd.data-export/1",
		"subjects": [{"id": "kept"}, {"id": "broken-doc"}, {"id": "never-exported"}]}))
	_write_file(fix_dir.path_join("thing/kept.json"), JSON.stringify({
		"schema": "dd.export/1", "id": "kept", "type": "thing"}))
	_write_file(fix_dir.path_join("thing/broken-doc.json"), "this is not json")
	var damaged_export := loader.load_export(fix_dir, "")
	var problems_text := "\n".join(damaged_export["problems"])
	var incomplete_text := "\n".join(damaged_export["incomplete"])
	_check("a subject whose document cannot be read is named as a problem",
			problems_text.contains("broken-doc"))
	_check("it is not also claimed never exported",
			not incomplete_text.contains("broken-doc"))
	_check("a data row the index never names is claimed never exported",
			incomplete_text.contains("never-exported is in data.json but was never exported as a subject."))

	# Failing loud: a record picking a subject that does not exist.
	var bogus := record.duplicate(true)
	(bogus["choices"] as Dictionary)["hair"] = "no-such-subject"
	problems = doll.apply(loader, data, bogus)
	_check("a record picking a missing subject fails loud", not problems.is_empty())

	if _failures == 0:
		print("TESTBED OK")
	else:
		printerr("TESTBED FAILED: %d check(s) failed" % _failures)
	get_tree().quit(1 if _failures > 0 else 0)


func _write_file(path: String, text: String) -> void:
	var f := FileAccess.open(path, FileAccess.WRITE)
	f.store_string(text)
	f.close()


func _check(check_name: String, ok: bool) -> void:
	if ok:
		print("TESTBED CHECK PASS: ", check_name)
	else:
		_failures += 1
		printerr("TESTBED CHECK FAIL: ", check_name)


func _read_record(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		return {}
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	return parsed if parsed is Dictionary else {}
