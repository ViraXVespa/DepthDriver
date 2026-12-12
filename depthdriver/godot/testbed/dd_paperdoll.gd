class_name DDPaperdoll
extends Node2D

## Assembles a paperdoll from a DepthDriver export plus a record.
##
## A record (schema dd.testbed-record/1) is a list of DepthDriver
## subject ids plus the choices among them — never baked art:
##   {"schema": "dd.testbed-record/1",
##    "base": "<subject id>",
##    "choices": {"<slot>": "<subject id>", ...},
##    "tunables": {"draw_scale": 2}}
## The base subject's exported paperdoll rows say where each slot
## sits: x and y in pixels on the subject's canvas, layer (the
## stacking order; the base picture is 0), scale and rotation.
## Layer art is full-canvas, so a layer is drawn at its row's offset
## over the base. Applying a changed record re-derives the whole
## assembly from the export and the record alone — that
## re-derivation, identical every time, is the round-trip the
## testbed exists to prove.

var _data: Dictionary = {}
var _record: Dictionary = {}
var _loader: DDExportLoader = null


## (Re)builds the assembly. Returns plain-words problems; a slot
## with no choice is simply left empty, but a choice naming a
## subject outside the export, or art that is not there, is a
## problem — the testbed never substitutes placeholder art.
func apply(loader: DDExportLoader, data: Dictionary, record: Dictionary) -> Array[String]:
	var problems: Array[String] = []
	_loader = loader
	_data = data
	_record = record
	for child in get_children():
		remove_child(child)
		child.queue_free()
	scale = Vector2.ONE
	var subjects: Dictionary = data.get("subjects", {})
	var base_id := str(record.get("base", ""))
	if not subjects.has(base_id):
		problems.append("The record's base subject '%s' is not in the export." % base_id)
		return problems
	var base: Dictionary = subjects[base_id]
	var draw := effective_draw_scale(base, record)
	scale = Vector2(draw, draw)
	var base_sprite := _sprite(loader.subject_art_path(base), "base", Vector2.ZERO, 0,
			1.0, 0.0, problems, base_id + "'s front picture")
	if base_sprite != null:
		add_child(base_sprite)
	var rows: Array = []
	for row in base.get("paperdoll", []):
		if row is Dictionary and row.has("slot"):
			rows.append(row)
	rows.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return int(a.get("layer", 0)) < int(b.get("layer", 0)))
	var choices: Dictionary = record.get("choices", {})
	for row in rows:
		var slot := str(row["slot"])
		if not choices.has(slot):
			continue
		var chosen_id := str(choices[slot])
		if not subjects.has(chosen_id):
			problems.append("Slot '%s': the record picks '%s', which is not in the export." % [slot, chosen_id])
			continue
		var chosen: Dictionary = subjects[chosen_id]
		var sprite := _sprite(loader.layer_art_path(chosen, slot), "layer_" + slot,
				Vector2(float(row.get("x", 0)), float(row.get("y", 0))),
				int(row.get("layer", 0)), float(row.get("scale", 1)), float(row.get("rotation", 0)),
				problems, chosen_id + "'s " + slot + " layer")
		if sprite != null:
			sprite.set_meta("slot", slot)
			sprite.set_meta("subject", chosen_id)
			add_child(sprite)
	return problems


## The draw scale a record derives: the record's own tunable wins
## over the base subject's exported draw_scale. An exempt base
## (exported draw_scale "exempt") declares no scale to apply: the
## assembly draws at natural size, and the record's tunable is how
## a scene stages it at the size that reads right there.
static func effective_draw_scale(base: Dictionary, record: Dictionary) -> float:
	var tunables: Dictionary = record.get("tunables", {})
	if tunables.has("draw_scale"):
		return float(tunables["draw_scale"])
	var declared = base.get("draw_scale", 1)
	return 1.0 if str(declared) == "exempt" else float(declared)


## Whether the base subject's export declares the scale exemption.
static func scale_exempt(base: Dictionary) -> bool:
	return str(base.get("draw_scale", "")) == "exempt"


func _sprite(path: String, node_name: String, pos: Vector2, z: int, scl: float,
		rot: float, problems: Array[String], what: String) -> Sprite2D:
	var tex := _loader.load_texture(path)
	if tex == null:
		problems.append("Missing art for %s (looked for %s)." % [what, path])
		return null
	var sprite := Sprite2D.new()
	sprite.name = node_name
	sprite.texture = tex
	sprite.centered = false  # canvas space: (0, 0) is the canvas corner, as in the exported rows
	sprite.position = pos
	sprite.z_index = z
	sprite.scale = Vector2(scl, scl)
	sprite.rotation_degrees = rot
	sprite.set_meta("art", path)
	return sprite


## A canonical description of what was actually assembled, read back
## from the built nodes in stacking order. The round-trip check
## compares two of these; if they differ, the re-derivation drifted.
func describe() -> Dictionary:
	var layers: Array = []
	var kids := get_children()
	kids.sort_custom(func(a: Node, b: Node) -> bool: return (a as CanvasItem).z_index < (b as CanvasItem).z_index)
	for kid in kids:
		if kid is Sprite2D and kid.has_meta("slot"):
			layers.append({
				"slot": str(kid.get_meta("slot")), "subject": str(kid.get_meta("subject")),
				"x": kid.position.x, "y": kid.position.y, "layer": kid.z_index,
				"scale": kid.scale.x, "rotation": kid.rotation_degrees,
				"art": str(kid.get_meta("art"))})
	var subjects: Dictionary = _data.get("subjects", {})
	var base: Dictionary = subjects.get(str(_record.get("base", "")), {})
	return {"base": str(_record.get("base", "")), "draw_scale": scale.x,
			"scale_exempt": scale_exempt(base), "layers": layers}
