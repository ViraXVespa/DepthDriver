class_name DDPreviewStage
extends Node2D

## The preview stage: one changed subject on stage in the game,
## filmed. DepthDriver's preview run packs a copy of the game with
## the subject's fresh export and the changed picture as its art,
## places this scene in the copy, and records it with Godot's
## movie writer — so a change can be watched moving in the engine
## before it is approved into the real game. The camera pushes in
## slowly across the run, so the film shows the subject alive in
## the engine rather than a still photograph of it.
##
## The stage reports like the rest of the testbed: problems are
## printed in plain words (PREVIEW PROBLEM: ...) and the scene
## quits with exit code 1; a clean staging prints PREVIEW OK.
##
## User arguments after "--":
##   --dd-export <dir>   the export folder inside the copy
##   --dd-art <dir>      the art folder the changed picture was packed into
##   --dd-subject <id>   the subject to show
##   --dd-view <view>    the view to show ("front" unless named)
##   --dd-frames <n>     frames to hold for (the driver films this many)

var _camera: Camera2D
var _frame := 0
var _frames := 150


func _ready() -> void:
	var args := _user_args()
	_frames = int(args.get("frames", "150"))
	var here := (get_script() as Script).resource_path.get_base_dir()
	var loader := DDExportLoader.new()
	var data := loader.load_export(str(args.get("export", here.path_join("sample/export"))),
			str(args.get("art", here.path_join("sample/art"))))
	var problems: Array[String] = []
	for problem in data.get("problems", []):
		problems.append(str(problem))
	var subject_id := str(args.get("subject", ""))
	if subject_id.is_empty():
		problems.append("no subject was named for the preview")
	var stage := DDSubjectStage.new()
	if problems.is_empty():
		problems = stage.show_subject(loader, data, subject_id, str(args.get("view", "front")))
	if not problems.is_empty():
		for problem in problems:
			print("PREVIEW PROBLEM: " + problem)
		get_tree().quit(1)
		return
	# Centre the subject on the stage and aim the camera at it.
	var desc := stage.describe()
	var tex_size: Vector2 = desc["texture_size"]
	stage.position = -tex_size * float(desc["draw_scale"]) / 2.0
	add_child(stage)
	_camera = Camera2D.new()
	add_child(_camera)
	_camera.make_current()
	var layer := CanvasLayer.new()
	layer.layer = 10
	add_child(layer)
	var caption := Label.new()
	var doc := stage.current()
	caption.text = "%s (%s) — preview, not in the game yet" % [doc.get("name", subject_id), doc.get("type", "")]
	caption.position = Vector2(16, 12)
	layer.add_child(caption)
	print("PREVIEW OK %s" % subject_id)


func _process(_delta: float) -> void:
	_frame += 1
	if _camera:
		# A slow push-in across the whole run: 1.0 up to 1.18.
		var t := clampf(float(_frame) / float(maxi(_frames, 1)), 0.0, 1.0)
		var zoom := 1.0 + 0.18 * t
		_camera.zoom = Vector2(zoom, zoom)
	if _frame >= _frames:
		get_tree().quit(0)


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
