"""Real drifting (pure Python): a rear-drive car with tyres, a gearbox and a driver, instead of a scripted slide.

The car is a rigid body on the road plane with two axles. Its tyres have a grip peak and fall off as they slide, the rear pair
is driven through an engine and gears, and weight moves between the axles as it brakes and accelerates. Oversteer, counter-steer
and the pendulum swing between corners are not animated: they come out of those forces.

The driver works the way a drifter does: brake and turn in, flick the car the other way to load it, grab the handbrake to break
the rear loose, then steer against the slide and hold it on the throttle. Two light hands keep a film car on a 7 m road (a person
crashes sometimes, and a shot cannot): a bounded push towards the line, and a bounded yaw correction. Everything visible comes from
the tyres; those hands are at most a third of what the tyres do.

The numbers are a tuned AE86: about a tonne, 2.4 m wheelbase, real gear ratios, and roughly twice the standard engine's torque,
because 130 horsepower cannot hold a drift at this speed.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

GRAVITY = 9.81
MASS = 1000.0
YAW_INERTIA = 1500.0
WHEELBASE = 2.4
CG_FRONT = 1.1          # centre of mass to the front axle
CG_REAR = 1.3
CG_HEIGHT = 0.48
WHEEL_R = 0.29
GRIP_PEAK = 1.08
GRIP_SLIDE = 0.86
SLIP_AT_PEAK = 0.055
CORNERING = 95000.0     # N per radian, for the driver's estimate of an axle
GEARS = (3.587, 2.022, 1.384, 1.0, 0.861)
FINAL = 4.3
REDLINE = 7800.0
IDLE = 950.0
PEAK_TORQUE = 310.0     # Nm: tuned
ENGINE_INERTIA = 0.16
MAX_STEER = math.radians(52.0)
STEER_RATE = math.radians(620.0)  # per second: fast hands
SIM_HZ = 240
SUBSTEPS = 2
GUIDE_LIMIT = 0.36 * GRAVITY      # the most the invisible hand may push, as an acceleration
YAW_ASSIST_LIMIT = 2600.0         # Nm
ROLL_PER_G, PITCH_PER_G = 0.085, 0.045
BODY_HZ, BODY_DAMP = 1.55, 0.42
BRAKE_DECEL = 7.5
VMAX = 28.0


@dataclass
class State:
    t: float
    x: float
    y: float
    yaw: float
    vx: float
    vy: float
    r: float
    steer: float
    spin_f: float
    spin_r: float
    rpm: float
    gear: int
    throttle: float
    brake: float
    hand: bool
    rear_slip: float     # how hard the rear tyres are sliding: combined slip, 0 = grip
    s: float
    lateral: float
    ax: float
    ay: float
    body_roll: float
    body_pitch: float
    shifting: bool


def tyre(kappa: float, alpha: float, load: float) -> tuple[float, float]:
    """(longitudinal, lateral) force. Grip rises to a peak then falls as the tyre slides, and the two directions share it."""
    sy = math.tan(max(-1.4, min(1.4, alpha)))
    s = math.hypot(kappa, sy) + 1e-6
    mu = math.tanh(s / SLIP_AT_PEAK * 1.2) * (GRIP_SLIDE + (GRIP_PEAK - GRIP_SLIDE) * math.exp(-s / 0.45))
    force = mu * load
    return force * kappa / s, -force * sy / s


def engine_torque(rpm: float, throttle: float) -> float:
    """Full-load curve of a small high-revving four: peak near 5000, falling by the redline; closed throttle drags."""
    if rpm >= REDLINE:
        return -18.0
    x = max(0.0, min(1.0, (rpm - 1000.0) / 4000.0))
    curve = 0.55 + 0.45 * x * (2 - x)
    if rpm > 6500:
        curve *= 1.0 - 0.25 * (rpm - 6500) / 1300
    return PEAK_TORQUE * curve * throttle - 18.0 * (1 - throttle) * rpm / 6000


def _wrap(a: float) -> float:
    return (a + math.pi) % (2 * math.pi) - math.pi


def simulate(road, slip_of: Callable[[float], float], line_of: Callable[[float], float], speed_of: Callable[[float], float],
             seconds: float, *, start_s: float = 70.0, v0: float = 20.0, gain: float = 1.0, timed: bool = False) -> list[State]:
    """The car over *seconds*, one State per 1/SIM_HZ. *slip_of(s)*: the body angle the driver wants (radians, positive = nose
    left of travel). *line_of(s)*: the lateral position wanted. *speed_of(s)*: the speed wanted, or *speed_of(s, t)* when *timed*: a
    chaser reads the car ahead, and that depends on when."""
    x0, y0, _, h0, _ = road.at(start_s)
    x, y, yaw = x0, y0, h0
    vx, vy, r = v0, 0.0, 0.0
    gear = 3
    omega_r = v0 / WHEEL_R
    steer = spin_f = spin_r = 0.0
    s = start_s
    rpm = omega_r * GEARS[gear] * FINAL * 60 / (2 * math.pi)
    ax = ay = 0.0
    roll = pitch = roll_v = pitch_v = 0.0
    shift_until = -1.0
    hand_until = hand_ready = -1.0
    throttle = 0.0
    engine = rpm
    last_e = 0.0
    out: list[State] = []
    dt = 1.0 / (SIM_HZ * SUBSTEPS)
    w = 2 * math.pi * BODY_HZ
    steps = int(seconds * SIM_HZ) + 2
    for i in range(steps * SUBSTEPS):
        t = i * dt
        # where we are on the road
        for _ in range(4):
            px, py, _, ph, _ = road.at(s)
            ds = (x - px) * math.cos(ph) + (y - py) * math.sin(ph)
            s += ds
        px, py, pz, ph, kappa = road.at(s)
        e = -(x - px) * math.sin(ph) + (y - py) * math.cos(ph)  # left of the centre line is positive
        v = math.hypot(vx, vy) + 1e-6
        course = yaw + math.atan2(vy, vx)
        slip = _wrap(yaw - course)

        # the driver: what to do
        look = v * 0.18
        want_slip = slip_of(s + look) * gain
        want_v = speed_of(s + v * 0.1, t) if timed else speed_of(s + v * 0.1)
        want_e = line_of(s + look)
        sliding = abs(want_slip) > math.radians(9.0)
        grade = (road.at(s + 1.0)[2] - pz)

        # yaw: where the nose should point, and what that asks of the front tyres
        path_rate = kappa * v
        back_to_line = max(-0.35, min(0.35, -0.16 * (e - want_e)))  # the heading that would bring the car back to its line
        nose = ph + back_to_line + want_slip
        d_slip = (slip_of(s + look + 0.5 * v * dt * 40) - slip_of(s + look)) * gain / (0.5 * dt * 40) if v > 1 else 0.0
        want_r = path_rate + 4.2 * _wrap(nose - yaw) + 0.5 * d_slip
        alpha_r = math.atan2(vy - CG_REAR * r, max(abs(vx), 2.0))
        load_f = MASS * (GRAVITY * CG_REAR - CG_HEIGHT * ax) / WHEELBASE
        load_r = max(800.0, MASS * GRAVITY - load_f)
        load_f = max(800.0, load_f)
        kappa_r = (omega_r * WHEEL_R - vx) / max(abs(vx), 3.0)
        fxr, fyr = tyre(kappa_r, alpha_r, load_r)
        want_moment = YAW_INERTIA * 6.5 * (want_r - r)
        want_front = (want_moment + CG_REAR * fyr) / CG_FRONT
        want_front = max(-GRIP_PEAK * load_f, min(GRIP_PEAK * load_f, want_front))
        target = math.atan2(vy + CG_FRONT * r, max(abs(vx), 2.0)) + want_front / CORNERING
        target = max(-MAX_STEER, min(MAX_STEER, target))
        steer += max(-STEER_RATE * dt, min(STEER_RATE * dt, target - steer))

        # pedals, gears
        # one short pull on the handbrake to break the rear loose at the start of a slide, not a nervous hand
        if t >= hand_ready and t >= hand_until and sliding and abs(want_slip) > math.radians(16) and                 abs(slip) < 0.45 * abs(want_slip) and v > 9.0:
            hand_until, hand_ready = t + 0.28, t + 1.8
        hand = t < hand_until
        brake = max(0.0, min(1.0, (v - want_v - 0.4) / 2.5))
        if sliding:  # in a drift the throttle holds the rear tyres spinning, far faster than the road goes by
            kappa_want = 0.42 + 0.05 * (want_v - v) + 0.9 * (abs(want_slip) - abs(slip))  # too straight: more power swings it out
            kappa_want = max(0.12, min(1.1, kappa_want))
            brake *= 0.3
        else:
            kappa_want = 0.09 if v < want_v else 0.0
        omega_want = (vx * (1 + kappa_want)) / WHEEL_R
        ratio = GEARS[gear] * FINAL
        shifting = t < shift_until
        clutch_in = shifting or hand
        pedal = 0.0 if (brake > 0.05 or clutch_in) else max(0.0, min(1.0, 0.25 + 1.6 * (omega_want - omega_r)))
        throttle += (pedal - throttle) * min(1.0, dt / (0.05 if pedal > throttle else 0.03))  # a foot, not a switch
        road_rpm = max(0.0, vx) / WHEEL_R * ratio * 60 / (2 * math.pi)  # what this gear asks at this road speed
        if not shifting:
            floor_gear = 1 if (sliding or v > 11.0) else 0  # a drifter holds second: first would just spin up to the limiter
            if road_rpm > 7300 and gear < len(GEARS) - 1:
                gear += 1
                shift_until = t + 0.14
            elif gear > floor_gear and road_rpm < 3700 and vx > 4:
                gear -= 1  # with a blip of the throttle on the way down: that is the bark before a corner
                shift_until = t + 0.16
            ratio = GEARS[gear] * FINAL
        wheel_rpm = max(IDLE, omega_r * ratio * 60 / (2 * math.pi))
        if clutch_in:  # the engine is free: it falls towards the next gear's speed, or is blipped up to it
            match = max(IDLE, omega_r * ratio * 60 / (2 * math.pi)) if shifting else max(5200.0, wheel_rpm)
            engine += max(-9000 * dt, min(14000 * dt, match - engine))
            rpm = engine
        else:
            engine += max(-30000 * dt, min(30000 * dt, wheel_rpm - engine))  # the clutch biting: fast, but not instant
            rpm = engine
        torque = engine_torque(rpm, throttle) * ratio * 0.9 if not clutch_in else 0.0
        inertia = ENGINE_INERTIA * ratio * ratio + 2.2 if not clutch_in else 2.2

        # forces
        brake_force = brake * MASS * BRAKE_DECEL
        rear_brake = brake_force * 0.3 * WHEEL_R + (3200.0 if hand else 0.0)
        omega_r += (torque - fxr * WHEEL_R - math.copysign(min(abs(rear_brake), abs(omega_r) * inertia / dt), omega_r)) / inertia * dt
        omega_r = max(0.0, omega_r)
        alpha_f = math.atan2(vy + CG_FRONT * r, max(abs(vx), 2.0)) - steer
        fxf = -min(brake_force * 0.7, GRIP_PEAK * load_f * 0.9) * (1 if vx > 0 else -1)
        _, fyf = tyre(fxf / max(load_f, 1.0) * 0.05, alpha_f, load_f)
        c, sn = math.cos(steer), math.sin(steer)
        drag = 0.42 * v * vx + 150.0 * (1 if vx > 0 else -1)

        # the two light hands
        de = (e - last_e) / dt
        last_e = e
        guide = max(-GUIDE_LIMIT, min(GUIDE_LIMIT, -2.6 * (e - want_e) - 2.6 * de))
        lat_x = -math.sin(ph - yaw) * guide * 1.0
        lat_y = math.cos(ph - yaw) * guide * 1.0
        assist = max(-YAW_ASSIST_LIMIT, min(YAW_ASSIST_LIMIT, 700.0 * (want_r - r)))

        ax = (fxr + fxf * c - fyf * sn - drag) / MASS
        ay = (fyr + fyf * c + fxf * sn) / MASS
        slope_f = grade * math.cos(_wrap(yaw - ph))
        slope_l = -grade * math.sin(_wrap(yaw - ph))
        dvx = ax + r * vy + lat_x - GRAVITY * slope_f
        dvy = ay - r * vx + lat_y - GRAVITY * slope_l
        dr = (CG_FRONT * (fyf * c + fxf * sn) - CG_REAR * fyr + assist) / YAW_INERTIA
        vx += dvx * dt
        vy += dvy * dt
        r += dr * dt
        yaw += r * dt
        cy, sy = math.cos(yaw), math.sin(yaw)
        x += (vx * cy - vy * sy) * dt
        y += (vx * sy + vy * cy) * dt
        spin_f += vx / WHEEL_R * dt
        spin_r += omega_r * dt

        # the body on its springs: it leans out in a corner, dives under braking, squats under power, then settles
        roll_v += (-2 * BODY_DAMP * w * roll_v - w * w * (roll - ROLL_PER_G * ay / GRAVITY)) * dt
        roll += roll_v * dt
        pitch_v += (-2 * BODY_DAMP * w * pitch_v - w * w * (pitch + PITCH_PER_G * ax / GRAVITY)) * dt
        pitch += pitch_v * dt

        if i % SUBSTEPS == 0:
            out.append(State(t, x, y, yaw, vx, vy, r, steer, spin_f, spin_r, rpm, gear, throttle, brake, hand,
                             math.hypot(kappa_r, math.tan(max(-1.4, min(1.4, alpha_r)))), s, e, ax, ay, roll, pitch, shifting))
    return out


__all__ = ["State", "simulate", "tyre", "engine_torque"]
