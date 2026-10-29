extends Node3D
## AnimationForge previs player (Godot 4). Plays previs.json + tracks.bin, one animatic frame per engine frame.
##
## Everything that moves was computed by the Python compiler (services/previs/compile.py) from the same code the final
## render uses; this script only places meshes and draws captions. Protocol on stdout (the server reads it):
##   PREVIS_READY <frames>   PREVIS_PROGRESS <done> <total>   PREVIS_DONE <frames>   PREVIS_ERROR <message>

const DOC_PATH := "res://previs.json"
const TRACKS_PATH := "res://tracks.bin"

var doc: Dictionary
var floats: PackedFloat32Array
var total := 0
var frame := 0
var cam: Camera3D
var sun: DirectionalLight3D
var env: Environment
var shots: Array = []           # per shot: {root, chars: [[MeshInstance3D...]], props: [{mesh, flagged}]}
var shot_starts: Array = []
var current := -1
var info: Label
var caption: Label
var flag_label: Label
var caption_bg: ColorRect
var per_char := 0
var per_cam := 7


func fail(message: String) -> void:
	print("PREVIS_ERROR ", message)
	get_tree().quit(2)


func _ready() -> void:
	var f := FileAccess.open(DOC_PATH, FileAccess.READ)
	if f == null:
		return fail("cannot open previs.json")
	var parsed = JSON.parse_string(f.get_as_text())
	if typeof(parsed) != TYPE_DICTIONARY or parsed.get("schema", "") != "animationforge.previs/1":
		return fail("previs.json is not an animationforge.previs/1 document")
	doc = parsed
	var b := FileAccess.open(TRACKS_PATH, FileAccess.READ)
	if b == null:
		return fail("cannot open tracks.bin")
	floats = b.get_buffer(b.get_length()).to_float32_array()
	per_char = int(doc["floats_per_char"])
	per_cam = int(doc["floats_per_camera"])
	var expected := 0
	for s in doc["shots"]:
		expected += int(s["frames"]) * (per_cam + per_char * s["chars"].size())
	if floats.size() != expected:
		return fail("tracks.bin holds %d floats, previs.json describes %d" % [floats.size(), expected])
	total = int(doc["frames"])
	_build_world()
	for s in doc["shots"]:
		shots.append(_build_shot(s))
		shot_starts.append(int(s["frame0"]))
	_build_overlay()
	print("PREVIS_READY ", total)


func _color(hex: String, factor := 1.0) -> Color:
	var c := Color(hex)
	return Color(c.r * factor, c.g * factor, c.b * factor, 1.0)


func _material(color: Color, emissive := false) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = color
	m.roughness = 0.9
	if emissive:
		m.emission_enabled = true
		m.emission = color
		m.emission_energy_multiplier = 0.6
	return m


func _build_world() -> void:
	env = Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(0.82, 0.84, 0.9)
	env.ambient_light_energy = 0.32
	var we := WorldEnvironment.new()
	we.environment = env
	add_child(we)
	sun = DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-52, -28, 0)
	sun.shadow_enabled = true
	add_child(sun)
	cam = Camera3D.new()
	cam.keep_aspect = Camera3D.KEEP_WIDTH   # fov below is the horizontal field of view, as the compiler computed it
	cam.near = 0.05
	cam.far = 400.0
	cam.current = true
	add_child(cam)


func _part_mesh(p: Dictionary) -> Mesh:
	var size: Array = p["size"]
	match p["shape"]:
		"box":
			var bm := BoxMesh.new()
			bm.size = Vector3(size[0], size[1], size[2])
			return bm
		"sphere":
			var sm := SphereMesh.new()
			sm.radius = size[0]
			sm.height = size[0] * 2.0
			return sm
		_:
			var cm := CapsuleMesh.new()
			cm.radius = size[0]
			cm.height = size[1]
			return cm


func _build_shot(s: Dictionary) -> Dictionary:
	var root := Node3D.new()
	root.visible = false
	add_child(root)
	var floor_mesh := MeshInstance3D.new()
	var plane := PlaneMesh.new()
	plane.size = Vector2(60, 60)
	floor_mesh.mesh = plane
	floor_mesh.material_override = _material(_color(s["floor"]))
	root.add_child(floor_mesh)
	var props: Array = []
	for pr in s["props"]:
		var mi := MeshInstance3D.new()
		var bm := BoxMesh.new()
		bm.size = Vector3(pr["size"][0], pr["size"][1], pr["size"][2])
		mi.mesh = bm
		mi.position = Vector3(pr["center"][0], pr["center"][1], pr["center"][2])
		mi.material_override = _material(Color(1.0, 0.18, 0.15) if pr["flagged"] else _color(s["prop_color"]),
										 pr["flagged"])
		root.add_child(mi)
		props.append(mi)
	var chars: Array = []
	for c in s["chars"]:
		var nodes: Array = []
		for p in doc["parts"]:
			var mi := MeshInstance3D.new()
			mi.mesh = _part_mesh(p)
			mi.material_override = _material(_color(c["colors"][p["role"]]))
			root.add_child(mi)
			nodes.append(mi)
		chars.append(nodes)
	return {"root": root, "chars": chars, "props": props}


func _label(size: int, align: int) -> Label:
	var l := Label.new()
	l.add_theme_font_size_override("font_size", size)
	l.add_theme_color_override("font_color", Color.WHITE)
	l.add_theme_color_override("font_outline_color", Color(0, 0, 0, 0.9))
	l.add_theme_constant_override("outline_size", maxi(2, size / 6))
	l.horizontal_alignment = align
	return l


func _build_overlay() -> void:
	var h := int(doc["height"])
	var layer := CanvasLayer.new()
	add_child(layer)
	var unit := maxi(10, h / 24)
	info = _label(unit, HORIZONTAL_ALIGNMENT_LEFT)
	info.position = Vector2(unit, unit * 0.5)
	layer.add_child(info)
	var mark := _label(unit, HORIZONTAL_ALIGNMENT_RIGHT)
	mark.text = "PREVIS"
	mark.modulate = Color(1, 1, 1, 0.75)
	mark.anchor_left = 1.0
	mark.anchor_right = 1.0
	mark.offset_left = -unit * 8
	mark.offset_right = -unit
	mark.offset_top = unit * 0.5
	layer.add_child(mark)
	flag_label = _label(unit, HORIZONTAL_ALIGNMENT_LEFT)
	flag_label.add_theme_color_override("font_color", Color(1.0, 0.35, 0.3))
	flag_label.position = Vector2(unit, unit * 2.0)
	layer.add_child(flag_label)
	caption_bg = ColorRect.new()
	caption_bg.color = Color(0, 0, 0, 0.55)
	caption_bg.anchor_left = 0.06
	caption_bg.anchor_right = 0.94
	caption_bg.anchor_top = 0.82
	caption_bg.anchor_bottom = 0.97
	caption_bg.visible = false
	layer.add_child(caption_bg)
	caption = _label(int(unit * 0.95), HORIZONTAL_ALIGNMENT_CENTER)
	caption.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	caption.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	caption.anchor_left = 0.08
	caption.anchor_right = 0.92
	caption.anchor_top = 0.82
	caption.anchor_bottom = 0.97
	layer.add_child(caption)


func _shot_of(f: int) -> int:
	var idx := 0
	for i in range(shot_starts.size()):
		if f >= shot_starts[i]:
			idx = i
	return idx


func _timecode(seconds: float) -> String:
	return "%02d:%04.1f" % [int(seconds) / 60, fmod(seconds, 60.0)]


func _show(f: int) -> void:
	var si := _shot_of(f)
	var s: Dictionary = doc["shots"][si]
	var local := mini(f - int(s["frame0"]), int(s["frames"]) - 1)
	if si != current:
		if current >= 0:
			shots[current]["root"].visible = false
		shots[si]["root"].visible = true
		current = si
		env.background_color = _color(s["sky"])
		sun.light_energy = float(s["light"]) * 0.6
	var nchars: int = s["chars"].size()
	var base := int(s["float0"]) + local * (per_cam + per_char * nchars)
	var pos := Vector3(floats[base], floats[base + 1], floats[base + 2])
	var target := Vector3(floats[base + 3], floats[base + 4], floats[base + 5])
	cam.fov = floats[base + 6]
	cam.look_at_from_position(pos, target, Vector3.UP)
	var parts: int = doc["parts"].size()
	for ci in range(nchars):
		var nodes: Array = shots[si]["chars"][ci]
		var at := base + per_cam + ci * per_char
		for pi in range(parts):
			var o := at + pi * 7
			var q := Quaternion(floats[o + 3], floats[o + 4], floats[o + 5], floats[o + 6])
			nodes[pi].global_transform = Transform3D(Basis(q), Vector3(floats[o], floats[o + 1], floats[o + 2]))
	info.text = "SHOT %d/%d  %s   %s / %s" % [si + 1, doc["shots"].size(), s["id"],
		_timecode(float(f) / float(doc["fps"])), _timecode(float(doc["duration"]))]
	var said := ""
	for d in s["dialogue"]:
		if local >= int(d["f0"]) and local < int(d["f1"]):
			said = "%s: %s" % [d["speaker"], d["text"]]
	caption.text = said
	caption_bg.visible = said != ""
	var warn := ""
	for fl in s["flags"]:
		if local >= int(fl["f0"]) and local < int(fl["f1"]):
			warn = "OVERLAP  " + str(fl["text"])
	flag_label.text = warn


func _process(_delta: float) -> void:
	if total == 0:
		return
	if frame >= total:
		print("PREVIS_DONE ", total)
		get_tree().quit()
		return
	_show(frame)
	frame += 1
	if frame % 24 == 0:
		print("PREVIS_PROGRESS ", frame, " ", total)
