import { gazeMs, portraitMotion, rotation, watchGrades } from './portraitMotion'

// Orthographic portrait. Model coordinates are in logical pixels, +Z faces the viewer.
type Vec = [number, number, number]
type Surface = (u: number, v: number) => Vec
type Finish = 'skin' | 'gold' | 'silver' | 'glass' | 'freckle' | 'rim'
const { sin, cos, PI, abs, max, min, sqrt } = Math
const tau = PI * 2

function vertex(surface: Surface, u: number, v: number, finish: Finish) {
    const [x, y, z] = surface(u, v)
    const [a, b, c] = surface(u + 0.0001, v)
    const [d, e, f] = surface(u, v + 0.0001)
    const i = (b - y) * (f - z) - (c - z) * (e - y)
    const j = (c - z) * (d - x) - (a - x) * (f - z)
    const k = (a - x) * (e - y) - (b - y) * (d - x)
    const length = Math.hypot(i, j, k) || 1
    return { x, y, z, nx: i / length, ny: j / length, nz: k / length, finish,
        px: 0, py: 0, depth: 0, r: 0, g: 0, b: 0 }
}
type Vertex = ReturnType<typeof vertex>

function model() {
    const points: Vertex[] = []
    const triangles: [Vertex, Vertex, Vertex][] = []
    function patch(cols: number, rows: number, finish: Finish, surface: Surface) {
        for (let row = 0; row <= rows; row++) {
            for (let col = 0; col <= cols; col++) {
                const i = points.length
                points.push(vertex(surface, tau * col / cols, max(0.0001, min(0.9999, row / rows)), finish))
                if (!row || !col) continue
                const a = points[i - cols - 2], b = points[i - cols - 1]
                const c = points[i], d = points[i - 1]
                triangles.push([a, b, c], [c, d, a])
            }
        }
    }

    function oval(finish: Finish, x: number, y: number, z: number,
        w: number, h: number, depth: number, angle = 0, n = 16) {
        patch(2 * n, n, finish, (u, v) => {
            const dx = w * sin(u) * sin(PI * v), dz = depth * cos(u) * sin(PI * v)
            return [x + dx * cos(angle) + dz * sin(angle), y - h * cos(PI * v),
                z + dz * cos(angle) - dx * sin(angle)]
        })
    }

    // Broad cheeks and a softly flattened chin.
    patch(56, 32, 'skin', (u, v) => {
        const t = -cos(PI * v), radius = (1 - t * t) ** 0.42
        return [76 * radius * (1 + t * 0.09) * sin(u), 11 + 60 * t, 65 * radius * cos(u)]
    })

    // Scalloped fringe around the forehead, longer locks at the temples and back.
    patch(112, 30, 'gold', (u, v) => {
        const front = max(0, cos(u))
        const edge = 2.21 - 1.2 * min(1, front * 1.5) + 0.09 * abs(sin(6 * u))
        const t = edge * v
        const wave = cos(13 * u + 0.7 * sin(3 * t))
        const radius = (1 + 0.04 * wave * sin(t) - 0.27 * v ** 40) * sin(t) ** 0.76
        return [80 * radius * sin(u), 6 - 76 * cos(t) + 5 * v ** 12, 73 * radius * cos(u) - 2]
    })
    for (const side of [-1, 1]) {
        oval('silver', side * 62, -37, -16, 23, 24, 24)
        patch(48, 24, 'gold', (u, v) => {
            const r = sin(PI * v) ** 0.78 * (1 + 0.022 * sin(7 * u + 4 * v))
            const x = 26 * r * sin(u), y = -29 * cos(PI * v)
            return [side * 70 + 0.81 * x + side * 0.59 * y,
                -47 + 0.81 * y - side * 0.59 * x, -19 + 27 * r * cos(u)]
        })
        oval('skin', side * 78, 20, 1, 15, 16, 12)
        patch(8, 36, 'silver', (u, v) => {
            const r = 9 + 1.55 * cos(u)
            return [side * (83 + 0.48 * r * sin(tau * v)) + 1.55 * sin(u),
                37 + r * cos(tau * v), 6 + r * sin(tau * v)]
        })
        oval('rim', side * 36, 12, 55, 19.5, 16.8, 8, side * 0.49)
        oval('glass', side * 36, 12, 57, 17.5, 14.8, 10, side * 0.49, 22)
    }
    for (const [x, y, r] of [[-8, 17, 0.9], [-5, 10, 0.8], [0, 15, 1.2], [4, 18, 0.6],
        [-45, 31, 1], [-38, 33, 0.8], [-32, 31, 1], [-26, 34, 0.55], [-22, 30, 0.65],
        [21, 29, 0.85], [26, 32, 0.6], [33, 31, 1], [38, 34, 0.8], [42, 30, 0.7]]) {
        const t = (y - 12) / 64
        const z = 65 * sqrt((1 - t * t) ** 0.84 - (x / (76 * (1 + t * 0.09))) ** 2)
        oval('freckle', x, y, z, r, r, r, 0, 4)
    }
    return { points, triangles }
}

function light(p: Vertex, x: number, y: number, z: number) {
    const key = max(0, -0.5 * x - 0.65 * y + 0.57 * z)
    const edge = (1 - abs(z)) ** 3
    if (p.finish === 'skin') {
        const shadow = max(0, min(1, (19 - p.y) / 45))
        const blush = max(0, 1 - ((abs(p.x) - 44) / 27) ** 2 - ((p.y - 27) / 17) ** 2)
        const glow = 27 * key + 46 * edge + 43 * key ** 16 + 23 * max(0, y)
        p.r = 227 + glow - 23 * shadow
        p.g = 203 + glow - 53 * shadow - 25 * blush
        p.b = 181 + glow - 78 * shadow - 19 * blush
    } else if (p.finish === 'glass') {
        const sparkle = max(0, -0.43 * x - 0.46 * y + 0.778 * z) ** 85
        const soft = max(0, 0.57 * x - 0.43 * y + 0.7 * z) ** 32
        p.r = p.g = p.b = 6 + 92 * edge + 300 * sparkle + 122 * soft + 19 * key ** 8
    } else if (p.finish === 'gold' || p.finish === 'silver') {
        const silver = p.finish === 'silver'
        const band = sin(8 * y * z + 2 * x + 0.7)
        const shine = max(0, band) ** 4 + key ** 9 + edge
        const base = 133 + 122 * band + 84 * edge
        const lime = base * 1.24
        p.r = silver ? base + 300 * shine : lime * 0.79 + 170 * shine
        p.g = (silver ? base : lime) + 290 * shine
        p.b = silver ? p.r + 8 : 245 * shine ** 2
    } else {
        const rim = p.finish === 'rim'
        p.r = rim ? 230 + 25 * key : 157
        p.g = rim ? 206 + 44 * key : 100
        p.b = rim ? 177 + 70 * key : 72
    }
}

// Interpolate colour and depth across each triangle. A depth buffer handles
// overlapping strands, the curved face and the open centres of the hoops.
function renderer(ctx: CanvasRenderingContext2D) {
    const { width, height } = ctx.canvas
    const scale = width / 216
    ctx.fillStyle = 'black'
    ctx.fillRect(0, 0, width, height)
    ctx.strokeStyle = '#09512d'
    ctx.lineWidth = 1
    ctx.beginPath()
    for (let i = -10; i <= 10; i++) {
        ctx.moveTo(width / 2 + 16 * i, 0)
        ctx.lineTo(width / 2 + 29 * i, height)
    }
    for (let y = 6; y < height; y += 20 + y / 22) {
        ctx.moveTo(0, y)
        ctx.lineTo(width, y)
    }
    ctx.stroke()
    const grid = ctx.getImageData(0, 0, width, height)
    const image = ctx.createImageData(width, height)
    const depth = new Float32Array(width * height)
    const pixels = image.data
    const { points, triangles } = model()
    function triangle(a: Vertex, b: Vertex, c: Vertex) {
        const dx = b.px - a.px, dy = b.py - a.py
        const ex = c.px - a.px, ey = c.py - a.py
        const area = dx * ey - dy * ex
        if (abs(area) < 0.00001 || (area < 0 && a.finish !== 'silver' && a.finish !== 'gold')) return
        const left = max(0, Math.ceil(min(a.px, b.px, c.px)))
        const right = min(width - 1, max(a.px, b.px, c.px))
        const top = max(0, Math.ceil(min(a.py, b.py, c.py)))
        const bottom = min(height - 1, max(a.py, b.py, c.py))
        for (let y = top; y <= bottom; y++) {
            for (let x = left; x <= right; x++) {
                const u = ((x - a.px) * ey - (y - a.py) * ex) / area
                const v = ((y - a.py) * dx - (x - a.px) * dy) / area
                const w = 1 - u - v
                if (min(u, v, w) < -0.00001) continue
                const z = a.depth * w + b.depth * u + c.depth * v
                const i = y * width + x
                if (depth[i] >= z) continue
                depth[i] = z
                pixels[4 * i] = a.r * w + b.r * u + c.r * v
                pixels[4 * i + 1] = a.g * w + b.g * u + c.g * v
                pixels[4 * i + 2] = a.b * w + b.b * u + c.b * v
            }
        }
    }

    function draw({ yaw, roll, pitch, lift, sway }: ReturnType<typeof rotation>) {
        pixels.set(grid.data)
        depth.fill(-Infinity)
        const c = cos(yaw), s = sin(yaw), a = cos(roll), b = sin(roll)
        const f = cos(pitch), g = sin(pitch)
        for (const p of points) {
            const x = c * p.x + s * p.z, z = c * p.z - s * p.x
            const y = f * p.y - g * z
            p.px = width / 2 + scale * (sway + 11 * s + a * x - b * y)
            p.py = height / 2 + scale * (a * y + b * x - lift)
            p.depth = f * z + g * p.y
            const nx = c * p.nx + s * p.nz, nz = c * p.nz - s * p.nx
            const ny = f * p.ny - g * nz
            light(p, a * nx - b * ny, a * ny + b * nx, f * nz + g * p.ny)
        }
        for (const face of triangles) triangle(face[0], face[1], face[2])
        ctx.putImageData(image, 0, 0)
    }
    function hit(x: number, y: number) {
        const box = ctx.canvas.getBoundingClientRect()
        const col = Math.floor((x - box.left) * width / box.width)
        const row = Math.floor((y - box.top) * height / box.height)
        return col >= 0 && col < width && row >= 0 && row < height && depth[row * width + col] > -Infinity
    }
    return { draw, hit }
}

export function animate(ctx: CanvasRenderingContext2D) {
    const { draw, hit } = renderer(ctx)
    const { canvas } = ctx
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
    let motion = portraitMotion(performance.now())
    function toggle(event: MouseEvent | KeyboardEvent) {
        if (event instanceof KeyboardEvent) {
            if (event.key !== 'Enter' && event.key !== ' ') return
            event.preventDefault()
            if (event.repeat) return
        } else if (event.detail && !hit(event.clientX, event.clientY)) return
        canvas.setAttribute('aria-pressed', String(motion.toggleDance(performance.now())))
    }
    function follow(event: PointerEvent) {
        if (event.pointerType !== 'mouse') return
        const { left, top, width, height } = ctx.canvas.getBoundingClientRect()
        if (!width || !height) return
        motion.move((event.clientX - left) / width - 0.5, (event.clientY - top) / height - 0.5, performance.now())
    }
    let voice: HTMLAudioElement | null = null
    let playAt = Infinity
    function silence() {
        playAt = Infinity
        voice?.pause()
        voice = null
    }
    let frame = 0, last = -Infinity
    let unwatch: (() => void) | undefined
    function paint(now: number) {
        if (now - last >= 32) {
            if (voice && now >= playAt) {
                const late = now - playAt
                playAt = Infinity
                if (!voice.muted && late < 150) {
                    voice.currentTime = 0
                    voice.volume = 0.28
                    voice.playbackRate = 0.85
                    // Playback permission must never interrupt the animation or grade entry.
                    void voice.play().catch(() => {})
                }
            }
            draw(motion.sample(now))
            last = now
        }
        frame = requestAnimationFrame(paint)
    }
    function stop() {
        canvas.removeEventListener('click', toggle)
        canvas.removeEventListener('keydown', toggle)
        canvas.setAttribute('aria-pressed', 'false')
        silence()
        unwatch?.()
        unwatch = undefined
        cancelAnimationFrame(frame)
        document.removeEventListener('pointermove', follow, true)
    }
    function update() {
        stop()
        canvas.setAttribute('aria-disabled', String(reduced.matches))
        canvas.tabIndex = reduced.matches ? -1 : 0
        if (reduced.matches) return draw(rotation(0))
        canvas.addEventListener('click', toggle)
        canvas.addEventListener('keydown', toggle)
        document.addEventListener('pointermove', follow, { capture: true, passive: true })
        const now = performance.now()
        motion = portraitMotion(now)
        unwatch = watchGrades((grade, cell) => {
            const view = ctx.canvas.getBoundingClientRect()
            const box = cell.getBoundingClientRect()
            if (!view.width || !box.width) return
            const x = box.left + box.width / 2 - view.left - view.width / 2
            const y = box.top + box.height / 2 - view.top - view.height / 2
            const start = performance.now()
            motion.react(grade, x / view.width, y / view.width, start)
            silence()
            voice = canvas.parentElement!.querySelector<HTMLAudioElement>(`audio[data-grade="${grade}"]`)
            if (voice && !voice.muted) playAt = start + gazeMs
        })
        last = -Infinity
        paint(now)
    }
    update()
    reduced.addEventListener('change', update)
    return () => {
        reduced.removeEventListener('change', update)
        stop()
    }
}
