export function rotation(seconds: number) {
    return {
        yaw: 0.27 + 0.43 * Math.sin(0.52 * seconds),
        roll: -0.11 + 0.045 * Math.sin(0.7 * seconds),
        pitch: 0.085 + 0.045 * Math.cos(0.65 * seconds),
    }
}

export function portraitMotion(start: number) {
    let pose = rotation(0)
    let target: typeof pose | undefined
    let lastMove = -Infinity
    let previous = start
    let returning: typeof pose | undefined

    return {
        move(x: number, y: number, now: number) {
            // Offsets are measured in canvas widths and heights from its centre.
            target = { yaw: 0.68 * Math.tanh(x), pitch: -0.34 * Math.tanh(y), roll: -0.06 }
            returning = undefined
            lastMove = now
        },
        sample(now: number) {
            const elapsed = Math.max(0, Math.min(64, now - previous))
            previous = now
            const idle = rotation((now - start) / 1000)
            if (!target) {
                pose = idle
                return pose
            }
            const sinceTimeout = now - lastMove - 10000
            if (sinceTimeout >= 0) {
                // Blend into the moving idle pose over one second.
                if (!returning) returning = pose
                const t = Math.min(1, sinceTimeout / 1000)
                const mix = t * t * (3 - 2 * t)
                pose = t === 1 ? idle : interpolate(returning, idle, mix)
                if (t === 1) target = undefined
            } else {
                pose = interpolate(pose, target, 1 - Math.exp(-elapsed / 165))
            }
            return pose
        },
    }
}

function interpolate(a: ReturnType<typeof rotation>, b: ReturnType<typeof rotation>, amount: number) {
    return {
        yaw: a.yaw + (b.yaw - a.yaw) * amount,
        pitch: a.pitch + (b.pitch - a.pitch) * amount,
        roll: a.roll + (b.roll - a.roll) * amount,
    }
}
