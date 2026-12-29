"""FM radio housing, built with SolidCraft.

    python make_housing.py          build, write fm_radio_housing.sc, .step and STL files
    python make_housing.py check    also place the board, speakers, display and
                                    batteries inside and list collisions
    python make_housing.py assembly write fm_radio_assembly.sc with all of them

Millimetres. X right, Y up, Z towards the front. Origin: lower left corner of
the board outline, Z = 0 is the front (component) side of the board.
"""
import glob
import json
import math
import os
import re
import shutil
import subprocess
import struct
import sys
import zipfile


def find_program(name, pattern):
    """Find a program in PATH, or its newest version in Program Files."""
    folder = os.environ.get("ProgramFiles", "")
    found = glob.glob(os.path.join(folder, pattern, name + ".exe"))
    found.sort(key=lambda p: [int(n) for n in re.findall(r"\d+", p)])
    return shutil.which(name) or (found[-1] if found else name)


CLI = find_program("solidcraft-cli", "SolidCraft")
KICAD = find_program("kicad-cli", os.path.join("KiCad", "*", "bin"))
HERE = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")

# ---- Parts ----------------------------------------------------------------
BOARD_T = 1.6
BOARD_HOLES = [(17.02, 4.53), (95.03, 4.53), (25.02, 64.03), (85.03, 64.03)]
SPEAKERS = [(2.02, 37.52), (110.03, 37.52)]
SPEAKER_D, SPEAKER_H = 40, 18
MAGNET_D, MAGNET_H = 18, 6.2
DISPLAY = (57.27, 34.52)            # Centre of the display board
DISPLAY_VIEW = (57.27, 36.37)       # Centre of the visible area (datasheet)
# Spacer between the boards. The display's front is 13 mm above the board; its
# own board is 1.2 mm and the glass 3.8 mm thick (ERM12864-8 datasheet).
SPACER_H = 13 - 3.8 - 1.2
DISPLAY_HOLES = [(40.28, 14.53), (74.28, 14.53), (40.28, 54.53), (74.28, 54.53)]
SPACER_NOTCH = (54.0, 60.4, 2.5)    # x0, x1, height: leads of C6 and C8
WINDOW = (35.0, 22.4)               # Active area is 33.25 x 20.45
BUTTONS = [(29.02, 45.52), (29.02, 31.52), (83.03, 45.52), (83.03, 31.52),
           (35.02, 62.53), (49.02, 62.53), (63.02, 62.53), (77.03, 62.53)]
BUTTON_TOP, BUTTON_D = 10.5, 3.5    # Measured height above the board
POWER = (15.03, 62.52)
POWER_TIP = (2, 3)                  # Tip of the switch handle
POWER_STEP, POWER_TOP = 9.8, 12.5   # Where the tip begins and ends
# Flat 4xAAA holder with wires, cells upright on the drawing. It sits behind the
# middle of the board. It is wider than the space between the capacitors C9 and
# C11, so it lies in a recess of the lid, below the round side of C11.
BATTERY = (49.5, 52, 12.5)          # Measured; ASSUMED height with cells
BATTERY_PLAY = 0.4                  # On each side
LID_RECESS = 1.5
PINS_BELOW = 2.9                    # Solder pins behind the batteries
BATTERY_GAP = 0.9                   # Between batteries and the pins

# All screws: Bossard 1376705, BN 995 (DIN 7982 C), ST 2.2 x 9.5, 80 deg head
SCREW_L, SCREW_HEAD, SCREW_ANGLE = 9.5, 4.3, 80
SCREW_HOLE, SCREW_PILOT = 2.6, 1.8

# Telescopic antenna TL5-109-II, vertical, behind the left speaker, away from the
# noise of the RP2040
ANTENNA_X, ANTENNA_Z = -6, -8.5     # Axis of the tube
ANTENNA_D, ANTENNA_L = 5, 109       # Fixed tube, length with the flat end
ANTENNA_FLAT = (5, 15, 1.9)         # Flat end, ASSUMED centred on the axis
ANTENNA_HOLES = (3.8, 3.8 + 6.3)    # From the flat end
ANTENNA_Y = 0.5                     # Position of the flat end

# ---- Box ------------------------------------------------------------------
WALL = 2.0
EDGE = 1.0                                      # Chamfer of the outer edges
X0, X1, Y0, Y1 = -20.5, 132.5, -1.9, 69.4       # Inside
PANEL_IN, PANEL_OUT = 13.5, 16.0                # Front panel
FLOOR_IN = -(BOARD_T + PINS_BELOW + BATTERY_GAP + BATTERY[2])   # Back panel
FLOOR_OUT = FLOOR_IN - 3.5
CORNERS = [(-16, 2.8), (128, 2.8), (-16, 64.7), (128, 64.7)]
HOLE_D = 7.6                                    # Button holes
CAP_D = 7
# Black markings, flush with the front: text, x, y, height of capitals
MARK_T = 0.4                                    # Two layers of 0.2 mm
MARKS = [("TUNE", 29.02, 38.52, 3.6), ("+", 29.02, 51.9, 4.5),
         ("\u2212", 29.02, 25.1, 4.5),
         ("VOL", 83.03, 38.52, 3.6), ("+", 83.03, 51.9, 4.5),
         ("\u2212", 83.03, 25.1, 4.5), ("POWER", 15.03, 56.2, 3.4)]
MARKS += [(str(i + 1), BUTTONS[4 + i][0], 56.1, 3.8) for i in range(4)]
BAT = (58.2, 39.8)                              # Battery holder centre
OPEN_X0 = BAT[0] - BATTERY[0] / 2 - BATTERY_PLAY    # Hole in the glued frame
OPEN_X1 = BAT[0] + BATTERY[0] / 2 + BATTERY_PLAY
OPEN_Y0 = BAT[1] - BATTERY[1] / 2 - BATTERY_PLAY
OPEN_Y1 = BAT[1] + BATTERY[1] / 2 + BATTERY_PLAY
LID = (BAT[0] - 32.35, BAT[1] - 26.85, BAT[0] + 32.35, BAT[1] + 26.85)  # Hole in the back
FRAME = (LID[0] - 5, LID[1] - 5, LID[2] + 5, Y1 - 0.2)          # Glued inside
FRAME_T, BOSS_H = 2.5, 7.5
LID_SCREWS = [(BAT[0] - 27.65, BAT[1]), (BAT[0] + 27.65, BAT[1])]

cmds = []


def do(command, **params):
    cmds.append({"command": command, "params": params})


def op(body, new):
    return ({"operation": "new", "body_name": body} if new
            else {"operation": "join", "targets": [body]})


def slab(body, x0, y0, x1, y1, z0, z1, r, mode="join", **more):
    """Plate with rounded corners."""
    do("sketch.create", plane="XY", offset=str(z0))
    do("sketch.rectangle.rounded", p0=[x0, y0], p1=[x1, y1], radius=r)
    do("sketch.finish")
    extra = ({"operation": "new", "body_name": body} if mode == "new"
             else {"operation": mode, "targets": [body]})
    do("solid.extrude", distance=round(z1 - z0, 4), **extra, **more)


def screw_hole(body, x, y):
    """Countersunk hole through the back panel or the lid. The head ends
    0.3 mm below the surface. The cone prints without supports."""
    slope = math.tan(math.radians(SCREW_ANGLE / 2))
    d = SCREW_HEAD + 0.4 + 2 * 0.3 * slope
    cyl(body, x, y, FLOOR_OUT - 0.5, FLOOR_IN + 0.5, SCREW_HOLE, "cut")
    do("solid.cone", base=[x, y, FLOOR_OUT], diameter=round(d, 4),
       top_diameter=SCREW_HOLE, operation="cut", targets=[body],
       height=round((d - SCREW_HOLE) / 2 / slope, 4))


def cyl(body, x, y, z0, z1, d, mode="join"):
    extra = ({"operation": "new", "body_name": body} if mode == "new"
             else {"operation": mode, "targets": [body]})
    do("solid.cylinder", base=[x, y, z0], diameter=d,
       height=round(z1 - z0, 4), **extra)


def box(body, x, y, w, h, z0, z1, mode="join"):
    extra = ({"operation": "new", "body_name": body} if mode == "new"
             else {"operation": mode, "targets": [body]})
    do("solid.box", corner=[x - w / 2, y - h / 2, z0], length=w, width=h,
       height=round(z1 - z0, 4), **extra)


def inset(d):
    return X0 + d, Y0 + d, X1 - d, Y1 - d


def chamfer_outline(z):
    """Chamfer the outer edge of the front (z = PANEL_OUT) or the back."""
    x0, y0, x1, y1 = inset(-WALL)
    c = 4 * (1 - math.sqrt(0.5))                # Middle of a 4 mm corner
    xm, ym = (x0 + x1) / 2, (y0 + y1) / 2
    do("solid.chamfer", distance=EDGE, edges=[
        [round(x, 5), round(y, 5), z] for x, y in (
            (xm, y0), (xm, y1), (x0, ym), (x1, ym), (x0 + c, y0 + c),
            (x1 - c, y0 + c), (x0 + c, y1 - c), (x1 - c, y1 - c))])


def fill_corner(body, x, y, z0, z1):
    """Solid material between a corner screw post and the walls."""
    cx = X0 if x < 56 else X1
    cy = Y0 if y < 34 else Y1
    box(body, (x + cx) / 2, (y + cy) / 2, abs(x - cx) + 1, abs(y - cy) + 1,
        z0, z1)


def front():
    b = "Front"
    slab(b, *inset(-WALL), 0, PANEL_OUT, 4, "new")
    chamfer_outline(PANEL_OUT)
    slab(b, *inset(0), 0, PANEL_IN, 2, "cut")
    for x, y in CORNERS:
        fill_corner(b, x, y, 0, PANEL_IN + 0.5)
        cyl(b, x, y, 0, PANEL_IN + 0.5, 9.8)
        # Long post down to the back panel, 0.2 mm short so the box closes
        cyl(b, x, y, FLOOR_IN + 0.2, 0.5, 8.4)
        cyl(b, x, y, FLOOR_IN, FLOOR_IN + 9, SCREW_PILOT, "cut")
    for x, y in BOARD_HOLES:
        cyl(b, x, y, 0, PANEL_IN + 0.5, 5)
        cyl(b, x, y, 0, 10, SCREW_PILOT, "cut")
    for x, y in SPEAKERS:
        cyl(b, x, y, PANEL_IN - 4, PANEL_IN + 0.5, SPEAKER_D + 3.8)
        cyl(b, x, y, PANEL_IN - 4, PANEL_IN, SPEAKER_D + 0.8, "cut")
        cyl(b, x, y, PANEL_IN, PANEL_IN + 0.8, 36, "cut")   # Room to move
    do("sketch.create", plane="XY", offset=str(PANEL_IN - 0.5))
    for x, y in SPEAKERS:
        for row in range(-5, 6):
            for col in range(-6, 7):
                dx = (col + (row % 2) / 2) * 4.2
                dy = row * 4.2 * math.sqrt(3) / 2
                if math.hypot(dx, dy) <= 16.2:
                    do("sketch.circle.center", diameter=2.6,
                       center=[round(x + dx, 3), round(y + dy, 3)])
    do("sketch.finish")
    do("solid.extrude", distance=4, operation="cut", targets=[b])
    for x, y in BUTTONS + [POWER]:
        cyl(b, x, y, PANEL_IN - 1, PANEL_OUT + 1, HOLE_D, "cut")
    vx, vy = DISPLAY_VIEW
    w, h = WINDOW
    box(b, vx, vy, w, h, PANEL_IN - 1, PANEL_OUT + 1, "cut")
    do("solid.chamfer", distance=1.5, edges=[
        [vx, vy + h / 2, PANEL_OUT], [vx, vy - h / 2, PANEL_OUT],
        [vx + w / 2, vy, PANEL_OUT], [vx - w / 2, vy, PANEL_OUT]])


def marks():
    """Text let into the front, as a separate body for the second colour."""
    do("sketch.create", plane="XY", offset=str(PANEL_OUT - MARK_T))
    for text, x, y, h in MARKS:
        do("sketch.text", text=text, at=[x, y], height=h, font="Arial",
           bold=True, align="center", vertical_align="middle")
    do("sketch.finish")
    do("solid.extrude", distance=MARK_T, operation="new",
       body_name="Markings")
    n = sum(len(m[0]) for m in MARKS)
    do("solid.combine", target="Markings", operation="join",
       touching="one_body", tools=["Markings (%d)" % i for i in range(2, n + 1)])
    do("solid.combine", target="Front", tools=["Markings"], operation="cut",
       keep_tools=True)


def write_3mf(path, parts):
    """One object with several parts, turned face down for printing."""
    ns = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
    objects, components = [], []
    for number, name in enumerate(parts, 1):
        with open(HERE + "/" + name + ".stl", "rb") as f:
            data = f.read()
        index, triangles = {}, []
        for t in struct.iter_unpack("<12fH", data[84:]):
            tri = [index.setdefault(tuple(round(c, 4) for c in t[i:i + 3]),
                                    len(index)) for i in (3, 6, 9)]
            if len(set(tri)) == 3:
                triangles.append('<triangle v1="%d" v2="%d" v3="%d"/>'
                                 % tuple(tri))
        objects.append(
            '<object id="%d" name="%s" type="model"><mesh><vertices>%s'
            '</vertices><triangles>%s</triangles></mesh></object>' % (
                number, name, "".join('<vertex x="%.4f" y="%.4f" z="%.4f"/>'
                                      % v for v in index),
                "".join(triangles)))
        components.append('<component objectid="%d"/>' % number)
    n = len(parts) + 1
    model = ('<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" '
             'xmlns="%s"><resources>%s<object id="%d" name="Front" '
             'type="model"><components>%s</components></object></resources>'
             '<build><item objectid="%d" transform="1 0 0 0 -1 0 0 0 -1 '
             '%.3f %.3f %.3f"/></build></model>' % (
                 ns, "".join(objects), n, "".join(components), n,
                 128 - (X0 + X1) / 2, 128 + (Y0 + Y1) / 2, PANEL_OUT))
    pkg = "http://schemas.openxmlformats.org/package/2006/"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="%s'
                   'content-types"><Default Extension="rels" ContentType='
                   '"application/vnd.openxmlformats-package.relationships+xml"'
                   '/><Default Extension="model" ContentType="application/vnd.'
                   'ms-package.3dmanufacturing-3dmodel+xml"/></Types>' % pkg)
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8"?><Relationships '
                   'xmlns="%srelationships"><Relationship Target="/3D/3dmodel.'
                   'model" Id="rel0" Type="http://schemas.microsoft.com/'
                   '3dmanufacturing/2013/01/3dmodel"/></Relationships>' % pkg)
        z.writestr("3D/3dmodel.model", model)


def back():
    b = "Back"
    slab(b, *inset(-WALL), FLOOR_OUT, 0, 4, "new")
    chamfer_outline(FLOOR_OUT)
    slab(b, *inset(0), FLOOR_IN, 0, 2, "cut")
    # Lip that slides into the front part
    slab(b, *inset(-0.5), -5.6, 0, 2.5)
    slab(b, *inset(0.2), -1, 3, 1.8)
    # The wall gets thicker at 41 degrees, so the lip needs no supports
    slab(b, *inset(0), -5.6, -4, 2, "cut",
         taper=-round(math.degrees(math.atan(1.4 / 1.6)), 3))
    slab(b, *inset(1.4), -4, 3, 0.6, "cut")
    for x, y in CORNERS:
        box(b, x, y, 13, 13, 0, 4, "cut")          # Space for the front's posts
        cyl(b, x, y, -6, 0.5, 9.2, "cut")
        screw_hole(b, x, y)
    # Plain battery opening. The lid is screwed to the frame glued inside.
    slab(b, *LID, FLOOR_OUT - 0.5, FLOOR_IN + 0.5, 3, "cut")
    # Antenna: support for the flat end and a hole in the top wall. The support
    # ends before the round tube begins.
    top = ANTENNA_Z - ANTENNA_FLAT[2] / 2
    y_end = ANTENNA_Y + ANTENNA_FLAT[1] - 1.5
    box(b, ANTENNA_X, (Y0 - 0.5 + y_end) / 2, 9, y_end - Y0 + 0.5,
        FLOOR_IN - 0.5, top)
    for hole in ANTENNA_HOLES:
        cyl(b, ANTENNA_X, ANTENNA_Y + hole, FLOOR_IN + 0.5, top,
            SCREW_PILOT, "cut")
    do("solid.cylinder", base=[ANTENNA_X, Y1 - 1, ANTENNA_Z], axis=[0, 1, 0],
       diameter=ANTENNA_D + 0.6, height=WALL + 2, operation="cut", targets=[b])


def lid():
    b = "Battery_lid"
    x0, y0, x1, y1 = LID
    slab(b, x0 + 0.3, y0 + 0.3, x1 - 0.3, y1 - 0.3, FLOOR_OUT, FLOOR_IN,
         2.7, "new")
    box(b, BAT[0], BAT[1], OPEN_X1 - OPEN_X0, y1 - y0 + 2,
        FLOOR_IN - LID_RECESS, FLOOR_IN + 1, "cut")
    for x, y in LID_SCREWS:
        screw_hole(b, x, y)


def frame():
    b = "Battery_frame"
    slab(b, *FRAME, FLOOR_IN, FLOOR_IN + FRAME_T, 2, "new")
    for x, y in LID_SCREWS:
        cyl(b, x, y, FLOOR_IN, FLOOR_IN + BOSS_H, 6.4)
    slab(b, OPEN_X0, OPEN_Y0, OPEN_X1, OPEN_Y1, FLOOR_IN - 0.5,
         FLOOR_IN + BOSS_H + 0.5, 0.5, "cut")
    for x, y in LID_SCREWS:
        cyl(b, x, y, FLOOR_IN - 0.5, FLOOR_IN + BOSS_H + 0.5, SCREW_PILOT, "cut")


def spacer():
    """Frame between the board and the display, screwed from both sides. Open
    in the middle for the pin header, the chip and the flat cable."""
    b = "Display_spacer"
    x0, x1 = DISPLAY[0] - 20.9, DISPLAY[0] + 20.9       # Display is 42 x 47.5
    y0, y1 = DISPLAY[1] - 23.65, DISPLAY[1] + 23.65
    slab(b, x0, y0, x1, y1, 0, SPACER_H, 3, "new")
    # Thin on top (pin header), 2.5 mm elsewhere
    slab(b, x0 + 2.5, y0 + 2.5, x1 - 2.5, y1 - 1.5, -0.5, SPACER_H + 0.5, 1,
         "cut")
    for x, y in DISPLAY_HOLES:
        cyl(b, x, y, 0, SPACER_H, 6.4)
    for x, y in DISPLAY_HOLES:
        cyl(b, x, y, -0.5, SPACER_H + 0.5, SCREW_PILOT, "cut")
    n0, n1, h = SPACER_NOTCH
    box(b, (n0 + n1) / 2, y0 + 1.5, n1 - n0, 4, -0.5, h, "cut")


def cap(b, x, y, z0, z1):
    """Plain round cap, glued on. Printed with the top face down."""
    cyl(b, x, y, z0, z1, CAP_D, "new")
    do("solid.chamfer", distance=0.5, edges=[[x + CAP_D / 2, y, z1]])


def caps():
    for i, (x, y) in enumerate(BUTTONS):
        b = "Cap_%d" % (i + 1)
        cap(b, x, y, 6.5, 17.5)
        cyl(b, x, y, 6, BUTTON_TOP + 0.1, BUTTON_D + 0.3, "cut")
    x, y = POWER
    b = "Cap_power"
    cap(b, x, y, POWER_STEP + 0.1, 18.5)
    w, h = POWER_TIP
    box(b, x, y, w + 0.3, h + 0.3, POWER_STEP - 0.5, POWER_TOP + 0.1, "cut")


def insert_board():
    """The board with its parts. BOARD_STEP may name an exported STEP file."""
    path = os.environ.get("BOARD_STEP")
    if not path:
        path = os.path.join(os.environ.get("TEMP", HERE), "fm_radio_board.step")
        subprocess.run([KICAD, "pcb", "export", "step", "--subst-models",
                        "--force", "-o", path,
                        HERE + "/../kicad/fm_radio.kicad_pcb"],
                       check=True, stdout=subprocess.DEVNULL)
    do("file.insert_step", path=path.replace("\\", "/"),
       translate=[-124.97, 127.53, -1.51])


def color(value, *bodies, opacity=1):
    do("appearance.assign", bodies=list(bodies), color=value, opacity=opacity)


def contents(detailed=False):
    """Simple models of the parts missing in KiCad.

    The batteries are one block for the collision check, or a holder with
    cells when detailed."""
    for i, (x, y) in enumerate(SPEAKERS):
        b = "Speaker_%d" % (i + 1)
        bottom = PANEL_IN - SPEAKER_H
        cyl(b, x, y, PANEL_IN - 3, PANEL_IN, SPEAKER_D, "new")
        cyl(b, x, y, bottom + MAGNET_H, PANEL_IN - 2.9, 34)
        cyl(b, x, y, bottom, bottom + MAGNET_H + 0.1, MAGNET_D)
    x, y = DISPLAY
    box("Display", x, y, 42, 47.5, 8.0, 9.2, "new")
    box("Display", x, DISPLAY[1] + 23.75 - 7.16 - 16.65, 41.3, 33.3, 9.1, 13)
    w, h, t = ANTENNA_FLAT
    box("Antenna", ANTENNA_X, ANTENNA_Y + h / 2, w, h,
        ANTENNA_Z - t / 2, ANTENNA_Z + t / 2, "new")
    do("solid.cylinder", base=[ANTENNA_X, ANTENNA_Y + h - 0.1, ANTENNA_Z],
       axis=[0, 1, 0], diameter=ANTENNA_D, operation="join",
       height=ANTENNA_L - h + 0.1, targets=["Antenna"])
    x, y = BAT
    w, h, d = BATTERY
    z = FLOOR_IN - LID_RECESS
    if detailed:
        box("Battery_holder", x, y, w, h, z, z + 12.2, "new")
        box("Battery_holder", x, y, w - 2, h - 3, z + 1.2, z + 13, "cut")
        for i in range(4):
            do("solid.cylinder", base=[x + (i - 1.5) * 11.4, y - 22.25, z + 6.5],
               axis=[0, 1, 0], diameter=10.5, height=44.5, operation="new",
               body_name="Cell_%d" % (i + 1))
        return
    box("Batteries", x, y, w, h, z, z + d, "new")


def remove_paths(path):
    """Keep only file names of the imported models in a SolidCraft file."""
    with zipfile.ZipFile(path) as z:
        items = [(i, z.read(i)) for i in z.infolist()]
    with zipfile.ZipFile(path + ".tmp", "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in items:
            if info.filename == "document.json":
                data = re.sub(rb'("path":")(?:[^"\\]|\\.)*?([^"\\/]+")',
                              rb"\1\2", data)
            z.writestr(info, data)
    os.replace(path + ".tmp", path)


def run(name, *args):
    path = os.path.join(os.environ.get("TEMP", HERE), name)
    with open(path, "w") as f:
        json.dump({"commands": cmds}, f)
    return subprocess.run([CLI, "run", path, *args], capture_output=True,
                          text=True, encoding="utf8", timeout=300)


CHECK = sys.argv[1:] == ["check"]
front()
if not CHECK:           # They lie inside the front, and would slow the check
    marks()
back()
lid()
frame()
spacer()
caps()
PRINTED = ["Front", "Back", "Battery_lid", "Cap_power"]
PRINTED += ["Cap_%d" % (i + 1) for i in range(len(BUTTONS))]
PRINTED += ["Battery_frame", "Display_spacer"]

if __name__ == "__main__":
    if CHECK:
        contents()
        insert_board()
        do("inspect.interference", against="*", limit=60, bodies=PRINTED +
           ["Speaker_1", "Speaker_2", "Display", "Batteries", "Antenna"])
        r = run("housing_check.json", "--results")
    elif sys.argv[1:] == ["assembly"]:
        contents(detailed=True)
        color("#d8dde2", "Front", opacity=0.35)
        color("#d8dde2", "Back")
        color("#5b86b5", "Battery_lid")
        color("#e07b39", *PRINTED[3:-2])
        color("#101010", "Markings")
        color("#b35bb5", "Battery_frame")
        color("#4fa39a", "Display_spacer")
        color("#4a4a4a", "Speaker_1", "Speaker_2")
        color("#2458a6", "Display")
        color("#c9a227", "Antenna")
        color("#303030", "Battery_holder")
        color("#6f9e5b", "Cell_1", "Cell_2", "Cell_3", "Cell_4")
        insert_board()
        r = run("housing_assembly.json", "--quiet",
                "--save", HERE + "/fm_radio_assembly.sc")
        if r.returncode == 0:
            remove_paths(HERE + "/fm_radio_assembly.sc")
    else:
        for part in ("Front", "Back", "Battery_lid", "Battery_frame",
                     "Display_spacer", "Markings", "Cap_power", "Cap_1"):
            name = "Cap_button_8x" if part == "Cap_1" else part
            do("file.export_stl", path=HERE + "/" + name + ".stl",
               bodies=[part], quality="fine")
        r = run("housing.json", "--save", HERE + "/fm_radio_housing.sc",
                "--out", HERE + "/fm_radio_housing.step")
        if r.returncode == 0:
            write_3mf(HERE + "/Front_2_colors.3mf", ["Front", "Markings"])
    print(r.stdout)
    print(r.stderr, file=sys.stderr)
    sys.exit(r.returncode)
