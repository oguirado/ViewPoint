"""CPU clay renderer. World axes are approach (+X), set depth (+Y), and up (+Z)."""
from functools import lru_cache
from math import cos, hypot, pi, sin, sqrt

from PIL import Image, ImageDraw, ImageFont

W, H, AA = 640, 360, 2
FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
CREAM = (213, 187, 152)
DARK = (45, 63, 64)
TEAL = (120, 157, 147)
COPPER = (179, 103, 69)


def mix(a, b, t):
    return a + (b - a) * t


def add(point, x=0, y=0, z=0):
    return point[0] + x, point[1] + y, point[2] + z


def shade(color, gain):
    return tuple(max(0, min(255, round(channel * gain))) for channel in color)


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


class View:
    def __init__(self, camera):
        self.origin = camera['look_at']
        self.depth = camera['towards_camera']
        x, y, z = self.depth
        horizontal = hypot(x, y)
        size = sqrt(horizontal**2 + z*z)
        self.right = (-y / horizontal, x / horizontal, 0)
        self.up = (-x*z / (horizontal*size), -y*z / (horizontal*size), horizontal / size)
        self.scale = camera['px_per_meter'] * AA

    def point(self, p):
        relative = tuple(a - b for a, b in zip(p, self.origin))
        return (round(W*AA/2 + dot(relative, self.right)*self.scale),
                round(H*AA/2 - dot(relative, self.up)*self.scale))

    def poly(self, draw, points, fill, outline=None):
        draw.polygon([self.point(p) for p in points], fill=fill, outline=outline)

    def line(self, draw, points, fill, width=1):
        draw.line([self.point(p) for p in points], fill=fill, width=width*AA)

    def disc(self, draw, p, rx, rz, color, outline=None):
        x, y = self.point(p)
        rx, rz = rx*self.scale, rz*self.scale
        draw.ellipse((x-rx, y-rz, x+rx, y+rz), fill=color, outline=outline, width=AA)

    def box(self, draw, center, size, color, turn=0.0):
        hx, hy, hz = (d/2 for d in size)
        points = []
        for z in (-hz, hz):
            for x, y in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)):
                points.append(add(center, x*cos(turn)-y*sin(turn), x*sin(turn)+y*cos(turn), z))
        faces = (((0, 1, 5, 4), (sin(turn), -cos(turn), 0), 0.79),
                 ((1, 2, 6, 5), (cos(turn), sin(turn), 0), 0.61),
                 ((2, 3, 7, 6), (-sin(turn), cos(turn), 0), 0.72),
                 ((3, 0, 4, 7), (-cos(turn), -sin(turn), 0), 0.93),
                 ((4, 5, 6, 7), (0, 0, 1), 1.12))
        for indices, normal, light in faces:
            if dot(normal, self.depth) > 0:
                self.poly(draw, [points[i] for i in indices], shade(color, light), shade(color, light*0.75))

    def limb(self, draw, start, end, width, color):
        a, b = self.point(start), self.point(end)
        px = max(2, round(width*self.scale))
        draw.line((a, b), fill=shade(color, .43), width=px+2*AA)
        draw.line((a, b), fill=shade(color, .82), width=px)
        offset = -max(1, px//5)
        draw.line(((a[0]+offset, a[1]), (b[0]+offset, b[1])), fill=shade(color, 1.05), width=max(1, px//3))

    def shadow(self, draw, x, y, rx, ry, color):
        self.poly(draw, [(x+rx*cos(i*pi/16), y+ry*sin(i*pi/16), .003) for i in range(32)], color)


def panel(view, draw, x, y, z, width, height, color, bevel=.07):
    hw, hh = width/2, height/2
    corners = ((-hw+bevel,-hh), (hw-bevel,-hh), (hw,-hh+bevel), (hw,hh-bevel),
               (hw-bevel,hh), (-hw+bevel,hh),(-hw,hh-bevel),(-hw,-hh+bevel))
    view.poly(draw, [(x+dx, y, z+dz) for dx, dz in corners], color)


@lru_cache(maxsize=4)
def lettering(size):
    return ImageFont.truetype(FONT, size)


class Stage:
    def __init__(self, assets):
        self.views = {name: View(camera) for name, camera in assets['cameras'].items()}
        self.set = assets['set']
        self.backgrounds = {name: self.background(view) for name, view in self.views.items()}

    def background(self, view):
        canvas = Image.new('RGB', (W*AA, H*AA), (40, 58, 63))
        draw = ImageDraw.Draw(canvas)
        # Warm light across plaster. The baseboard and floor grid survive all camera cuts.
        for row in range(H*AA):
            t = row/(H*AA)
            draw.line((0, row, W*AA, row), fill=(round(44+33*t), round(57+32*t), round(62+24*t)))
        view.poly(draw, [(-24, 2.45, 0), (24, 2.45, 0), (24, -12, 0), (-24, -12, 0)], (86, 96, 93))
        view.poly(draw, [(-24, 1.80, 0), (24, 1.80, 0), (24, -12, 0), (-24, -12, 0)], (92, 101, 97))
        for x in range(-16, 17, 2):
            view.line(draw, [(x, 2.45, .005), (x, -10, .005)], (79, 91, 88))
        for y in (-6, -4, -2, 0, 2.45):
            view.line(draw, [(-20, y, 0), (20, y, 0)], (78, 89, 87))
        for x in (-7, -3.4, .2, 3.8, 7.4):
            view.line(draw, [(x, 2.44, .16), (x, 2.44, 5)], (60, 75, 77))
        view.box(draw, (0, 2.42, .09), (28, .07, .18), (78, 89, 85))
        view.poly(draw, [(-4.6,2.425,3.9),(-.55,2.425,3.9),(1.6,2.425,.35),(-2.55,2.425,.35)], (84, 94, 88))
        view.shadow(draw, 5.13, .20, 1.58, .92, (61, 73, 73))
        view.shadow(draw, 3.54, -.87, .75, .38, (68, 79, 77))
        for x in (4.17, 5.98):
            view.box(draw, (x, -.06, .36), (.19, .91, .72), (89, 83, 72))
        view.box(draw, (5.04, -.03, .70), (2.22, 1.07, .16), (140, 111, 84))
        view.box(draw, (5.13, -.08, 1.68), (2.03, 1.40, 1.81), (115, 112, 87))
        view.box(draw, (5.10, -.71, 1.70), (2.10, .18, 1.62), (168, 139, 100))
        panel(view, draw, 5.06, -.807, 1.70, 1.78, 1.30, (56, 60, 48), .16)
        for x in (5.91, 6.01):
            view.disc(draw, (x, -.816, 1.06), .037, .038, (58, 63, 55))
        for index in range(5):
            z = 1.36 + index*.11
            view.line(draw, [(6.154, -.25, z), (6.154, .44, z)], (64, 65, 53))
        view.box(draw, (3.38, -1.00, .42), (.63, .48, .84), (105, 114, 108))
        view.box(draw, (3.38, -.998, .89), (.83, .64, .16), (147, 145, 117))
        view.box(draw, (3.37, -1.04, .984), (.59, .37, .04), (60, 73, 64))
        label = view.point((3.37, -1.323, .845))
        draw.text(label, 'PLAY', anchor='mm', font=lettering(max(9, round(view.scale*.114))), fill=(251, 232, 188))
        return canvas

    def hand(self, pose):
        x, y, z = pose['pelvis']
        near = (x+pose['lean'], y-.43, z+.59)
        stride = pose['feet'][0]-pose['feet'][1]
        g, r = pose['gesture'], pose['reach']
        cap_x, cap_y, cap_z = self.set['cap_top']
        cap_top = cap_z-self.set['cap_travel']*pose['press']
        wrist_idle = add(near, x=.14-.17*stride+.31*g+pose['wrist_wave'], y=-.035, z=-.57+.96*g)
        wrist_press = (cap_x-.10, cap_y-.03, cap_top+.09)
        wrist = tuple(mix(a,b,r) for a,b in zip(wrist_idle,wrist_press))
        wrist = add(wrist, z=.26*sin(pi*r)+pose['fork_lift_m'])
        elbow = (mix(near[0], wrist[0], .54)-.07*g, mix(near[1], wrist[1], .43)-.13,
                 mix(near[2], wrist[2], .46)-.08-.13*g)
        end = add(wrist, x=.13, z=mix(-.13+.32*g,-.09,r))
        return near, elbow, wrist, end, cap_top

    def screen(self, view, draw, f, pose, on):
        x, y, z = self.set['screen_origin']
        y -= .016
        if not on:
            panel(view, draw, x, y, z, 1.63, 1.15, (24, 31, 29), .15)
            view.line(draw, [(x-.64, y-.002, z+.49), (x-.18, y-.002, z+.49)], (46, 53, 46))
            return
        panel(view, draw, x, y, z, 1.63, 1.15, (117, 183, 136), .15)
        panel(view, draw, x, y-.002, z, 1.55, 1.07, (88, 156, 115), .14)
        green = (32, 78, 69)
        # The CRT image is driven by the same head and fork pose, reflected toward GemDroid.
        head = (x-.06 - pose['tilt']*.42, y-.008, z+.17 + pose['look']*.035)
        torso = (x-.02, y-.009, z-.19)
        view.disc(draw, head, .229, .167, green)
        view.box(draw, torso, (.39, .015, .33), green)
        for side in (-1, 1):
            origin = add(head, x=.105*side, z=.12)
            tip = add(origin, x=.072*side, z=.17)
            view.limb(draw, origin, tip, .021, green)
            view.disc(draw, tip, .025, .025, green)
        start = add(torso, x=.20, z=.075)
        elbow = add(start, x=.10, z=-.09+.19*pose['gesture'])
        tip = add(elbow, x=.084+pose['wrist_wave']*.3, z=-.11+.35*pose['gesture'])
        view.limb(draw, start, elbow, .056, green)
        view.limb(draw, elbow, tip, .050, green)
        view.disc(draw, tip, .035, .036, green)
        for dx in (-.026, .024):
            view.limb(draw, tip, add(tip, x=dx+.02, z=-.055+.111*pose['gesture']), .017, green)
        for dx in (-.065, .024):
            view.disc(draw, add(head, x=dx, z=-.025), .018, .026, (197, 231, 170))
        for i in range(10):
            zz = z-.45+i*.10
            view.line(draw, [(x-.70,y-.02,zz), (x+.70,y-.02,zz)], (100, 169, 125) if (f//3+i)%8 else (127, 186, 129))
        view.disc(draw, (5.91, -.824, 1.06), .035, .035, (218, 229, 152))

    def robot(self, view, draw, pose, on):
        x, y, z = pose['pelvis']
        lean = pose['lean']
        stride = pose['feet'][0]-pose['feet'][1]
        view.shadow(draw, x-.12, y+.18, .98 + abs(stride)*.10, .38, (62, 75, 75))
        for index in (0, 1):
            yy = y + (.24 if index == 0 else -.26)
            fx, lift = pose['feet'][index], pose['lift'][index]
            ankle = (fx, yy, .235+lift)
            knee = (mix(x, fx, .54)+.17, yy, mix(z, .27+lift, .51))
            hip = (x, yy, z)
            view.limb(draw, hip, knee, .24, CREAM)
            view.disc(draw, knee, .126, .128, TEAL, DARK)
            view.limb(draw, knee, ankle, .20, TEAL)
            view.box(draw, add(ankle, x=.13, z=-.119), (.54, .34, .232), CREAM)
            view.box(draw, add(ankle, x=.125, z=-.217), (.56, .354, .037), DARK)
        shoulder = (x+lean, y, z+.59)
        far = add(shoulder, y=.40)
        far_elbow = add(far, x=.04+.18*stride, z=-.29)
        far_wrist = add(far_elbow, x=.12, z=-.27)
        view.limb(draw, far, far_elbow, .19, CREAM)
        view.limb(draw, far_elbow, far_wrist, .14, TEAL)
        view.box(draw, far_wrist, (.21,.16,.15), CREAM)
        view.box(draw, (x, y, z+.06), (.47, .61, .21), TEAL)
        view.box(draw, (x+lean*.5, y, z+.36), (.60, .74, .53), CREAM, -.08)
        view.box(draw, (x+lean*.58, y-.381, z+.37), (.26, .035, .20), COPPER, -.08)
        view.disc(draw, (x+lean*.60, y-.41, z+.377), .066, .064, (235, 188, 115))
        near, elbow, wrist, end, _ = self.hand(pose)
        view.disc(draw, near, .163, .162, TEAL, DARK)
        view.limb(draw, near, elbow, .205, CREAM)
        view.disc(draw, elbow, .115, .111, TEAL, DARK)
        view.limb(draw, elbow, wrist, .162, CREAM)
        view.limb(draw, wrist, add(wrist, x=.053), .16, TEAL)
        for yy in (-.058,.058):
            view.limb(draw, add(wrist,y=yy), add(end,y=yy), .054, CREAM)
            start_tip = tuple(mix(a,b,.69) for a,b in zip(wrist,end))
            view.limb(draw, add(start_tip,y=yy), add(end,y=yy), .054, (105,220,219))
        head_xyz = (x+lean+.035+pose['tilt']*.34, y, z+.89+pose['look']*.067)
        hx, hy, hz = head_xyz
        view.disc(draw, head_xyz, .424, .346, shade(CREAM,.63), DARK)
        view.disc(draw, add(head_xyz,x=-.038,z=.039), .363, .268, shade(CREAM,1.07))
        view.disc(draw, add(head_xyz,x=-.108,z=.123), .209, .112, shade(CREAM,1.17))
        face_x = mix(hx-.038, hx+.143, pose['focus'])
        face = (face_x, hy-.25, hz-.018+pose['look']*.025)
        view.disc(draw, face, .247, .125, DARK)
        for dx in (-.098,.093):
            view.disc(draw, add(face,x=dx), .046, .055, (208, 230, 158) if on else (195, 203, 155))
        for side in (-1,1):
            bottom = (hx+side*.18,hy+side*.065,hz+.22)
            tip = add(bottom,x=side*.15+pose['tilt']*.39,z=.318+side*pose['tilt']*.25)
            view.limb(draw,bottom,tip,.039,DARK)
            view.disc(draw,tip,.052,.051,COPPER)
            view.disc(draw,add(tip,x=-.013,z=.014),.021,.019,(225,159,106))

    def frame(self, camera_id, f, crt_on, pose):
        view = self.views[camera_id]
        canvas = self.backgrounds[camera_id].copy()
        draw = ImageDraw.Draw(canvas)
        on = f >= crt_on
        self.screen(view, draw, f, pose, on)
        x, y, top = self.set['cap_top']
        depth = self.set['cap_travel']*pose['press']
        view.box(draw, (x,y,top-.038-depth), (.42,.26,.076), (209,103,62))
        if camera_id != 'crt':
            self.robot(view, draw, pose, on)
        return canvas.resize((W, H), Image.Resampling.LANCZOS)

    def screen_probe(self, camera_id):
        # A screen-only swatch below and left of the moving silhouette.
        x, y, z = self.set['screen_origin']
        xx, yy = self.views[camera_id].point((x-.48, y-.019, z-.33))
        return [xx//AA, yy//AA]
