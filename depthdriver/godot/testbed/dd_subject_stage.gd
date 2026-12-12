class_name DDSubjectStage
extends Node2D

## Shows one exported subject on a stage: its picture at the size
## the export declares (the subject's canvas, scaled by its
## exported draw_scale), with the subject document kept in
## current() so a panel can show the record data a game would
## read — name, type, stats, dialog. A subject whose exported
## draw_scale is "exempt" has no declared size: it stages at
## natural size, and describe() names the exemption.

var _sprite: Sprite2D
var _doc: Dictionary = {}


func _init() -> void:
	_sprite = Sprite2D.new()
	_sprite.name = "Art"
	_sprite.centered = false
	add_child(_sprite)


## Shows the subject's picture for a view ("front" unless another
## view is named). Returns plain-words problems; missing art is a
## problem, never a placeholder.
func show_subject(loader: DDExportLoader, data: Dictionary, subject_id: String, view := "front") -> Array[String]:
	var problems: Array[String] = []
	var subjects: Dictionary = data.get("subjects", {})
	if not subjects.has(subject_id):
		problems.append("'%s' is not in the export." % subject_id)
		# A failure must not leave the previous subject on stage.
		# current() and describe() would otherwise report it as this show.
		_clear_stage()
		return problems
	var doc: Dictionary = subjects[subject_id]
	var path := loader.subject_art_path(doc, view)
	var tex := loader.load_texture(path)
	if tex == null:
		problems.append("Missing art for %s's %s picture (looked for %s)." % [subject_id, view, path])
		_clear_stage()
		return problems
	_doc = doc
	_sprite.texture = tex
	var declared = _doc.get("draw_scale", 1)
	var draw := 1.0 if str(declared) == "exempt" else float(declared)
	_sprite.scale = Vector2(draw, draw)
	_sprite.set_meta("art", path)
	return problems


func _clear_stage() -> void:
	_doc = {}
	_sprite.texture = null
	_sprite.scale = Vector2.ONE
	if _sprite.has_meta("art"):
		_sprite.remove_meta("art")


## The subject document on stage, exactly as exported.
func current() -> Dictionary:
	return _doc


## What the stage derived: identity, the applied draw scale, the
## art used, and the picture's true size. scale_exempt names the
## exemption when the subject's exported draw_scale declares it:
## the applied scale beside it is then the staging's choice
## (natural size here), not a fixed size the export imposed.
func describe() -> Dictionary:
	return {"id": str(_doc.get("id", "")), "type": str(_doc.get("type", "")),
			"draw_scale": _sprite.scale.x,
			"scale_exempt": str(_doc.get("draw_scale", "")) == "exempt",
			"art": str(_sprite.get_meta("art", "")) if _sprite.has_meta("art") else "",
			"texture_size": _sprite.texture.get_size() if _sprite.texture != null else Vector2.ZERO}
