type Grade = '2' | '3' | '4' | '5'
type Listener = (grade: Grade, cell: HTMLElement) => void
let listener: Listener | undefined
let sequence = 0

export function watchGrades(receive: Listener) {
    listener = receive
    return () => { if (listener === receive) listener = undefined }
}

// Capture the open viewer and input order before awaiting the server.
export function manualGrade(value: string, cell: HTMLElement | null) {
    const receive = listener
    if (!receive || !cell) return
    const id = ++sequence
    const grade = value.trim()
    if (grade !== '2' && grade !== '3' && grade !== '4' && grade !== '5') return
    return () => {
        if (id === sequence && listener === receive && cell.isConnected) receive(grade, cell)
    }
}

type Pose = { yaw: number, roll: number, pitch: number, lift: number, sway: number }

export function rotation(seconds: number): Pose {
    return {
        lift: 0, sway: 0,
        yaw: 0.27 + 0.43 * Math.sin(0.52 * seconds),
        roll: -0.11 + 0.045 * Math.sin(0.7 * seconds),
        pitch: 0.085 + 0.045 * Math.cos(0.65 * seconds),
    }
}

// All three paths loop continuously in the same small viewport.
function dancePose(style: number, elapsed: number): Pose {
    const beat = 2 * Math.PI * (elapsed % 1800) / 1800
    const swing = Math.sin(beat)
    if (style === 0) return {
        sway: 0, yaw: 0.42 * swing, roll: -0.38 * swing, pitch: 0.08, lift: 3 * Math.cos(2 * beat),
    }
    if (style === 1) return {
        sway: 0, yaw: 0.2 * swing, roll: 0.13 * swing, pitch: 0.16 * Math.cos(2 * beat),
        lift: 20 * swing ** 2 - 6,
    }
    // Sweep a figure eight, turning from one profile to the other.
    return {
        sway: 0, yaw: 1.12 * swing, roll: 0.23 * Math.cos(beat), pitch: 0.32 * Math.sin(2 * beat),
        lift: 4 * Math.cos(beat),
    }
}

export function portraitMotion(start: number) {
    let pose = rotation(0)
    let target: typeof pose | undefined
    let lastMove = -Infinity
    let previous = start
    let returning: typeof pose | undefined
    let visible = pose
    let base = pose
    let dance: number | undefined
    let transition: { from: Pose, start: number } | undefined
    let reaction: { grade: Grade, start: number, from: typeof pose, gaze: typeof pose } | undefined

    return {
        toggleDance(now: number) {
            dance = dance === undefined ? Math.floor(Math.random() * 3) : undefined
            transition = { from: base, start: now }
            return dance !== undefined
        },
        react(grade: Grade, x: number, y: number, now: number) {
            const distance = Math.hypot(0.7, x, y)
            const gaze = { yaw: 0.8 * x / distance, pitch: -0.55 * y / distance, roll: 0, lift: 0, sway: 0 }
            reaction = { grade, start: now, from: visible, gaze }
        },
        move(x: number, y: number, now: number) {
            // Offsets are measured in canvas widths and heights from its centre.
            target = { yaw: 0.68 * Math.tanh(x), pitch: -0.34 * Math.tanh(y), roll: -0.06, lift: 0, sway: 0 }
            returning = undefined
            lastMove = now
        },
        sample(now: number) {
            const elapsed = Math.max(0, Math.min(64, now - previous))
            previous = now
            const idle = rotation((now - start) / 1000)
            const sinceTimeout = now - lastMove - 10000
            if (!target) pose = idle
            else if (sinceTimeout >= 0) {
                // Blend into the moving idle pose over one second.
                if (!returning) returning = pose
                const t = Math.min(1, sinceTimeout / 1000)
                const mix = t * t * (3 - 2 * t)
                pose = t === 1 ? idle : interpolate(returning, idle, mix)
                if (t === 1) target = undefined
            } else {
                pose = interpolate(pose, target, 1 - Math.exp(-elapsed / 165))
            }
            // Continue tracking underneath the dance, and both underneath a grade gesture.
            base = pose
            if (transition) {
                const ms = Math.max(0, now - transition.start)
                if (dance !== undefined) base = dancePose(dance, ms)
                if (ms < 360) base = interpolate(transition.from, base, (1 - Math.cos(Math.PI * ms / 360)) / 2)
                else if (dance === undefined) transition = undefined
            }
            if (reaction && now - reaction.start >= returnAt(reaction.grade) + returnMs) reaction = undefined
            visible = reaction ? gesture(reaction.grade, reaction.from, reaction.gaze, base, now - reaction.start) : base
            return visible
        },
    }
}

export const gazeMs = 390
const returnMs = 510
// Voiced intervals at 0.85x speed, one beat per gesture.
const beats = { '2': 660, '3': 500, '4': 360, '5': 480 }
function returnAt(grade: Grade) {
    return gazeMs + (grade === '4' || grade === '5' ? 2 : 1) * beats[grade]
}

function gesture(grade: Grade, from: Pose, gaze: Pose, base: Pose, ms: number) {
    const ease = (t: number) => (1 - Math.cos(Math.PI * Math.max(0, t))) / 2
    if (ms < gazeMs) return interpolate(from, gaze, ease(ms / gazeMs))
    const end = returnAt(grade)
    if (ms >= end) return interpolate(gaze, base, ease((ms - end) / returnMs))
    const cycleMs = beats[grade]
    const phase = Math.PI * ((ms - gazeMs) % cycleMs) / cycleMs
    const pulse = Math.sin(phase) ** 2
    if (grade === '3') return { ...gaze, roll: 0.32 * pulse }
    if (grade === '2') return { ...gaze, yaw: gaze.yaw - 0.52 * Math.sin(2 * phase) * Math.sin(phase) }
    // Ease only the outer edges so the head passes through centre without stopping.
    const edge = Math.min(ms - gazeMs, end - ms)
    const envelope = ease(Math.min(1, 4 * edge / cycleMs))
    // Linger near each shoulder and shift the head as if pivoting below the chin.
    const wave = Math.sin(2 * phase)
    const lean = wave * (1.25 - 0.25 * wave ** 2) * envelope
    return {
        ...gaze, roll: 0.37 * lean, sway: 8 * lean,
        lift: grade === '5' ? 14 * pulse : 0,
    }
}

function interpolate(a: Pose, b: Pose, amount: number): Pose {
    return {
        sway: a.sway + (b.sway - a.sway) * amount,
        lift: a.lift + (b.lift - a.lift) * amount,
        yaw: a.yaw + (b.yaw - a.yaw) * amount,
        pitch: a.pitch + (b.pitch - a.pitch) * amount,
        roll: a.roll + (b.roll - a.roll) * amount,
    }
}
