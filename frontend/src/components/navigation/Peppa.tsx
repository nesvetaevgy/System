import { RefObject, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import '../dialog/Window98.css'

type Point = [number, number, number]

function portrait() {
    const points: Point[] = []
    const faces: number[][] = []
    const pupils = new Set<number[]>()
    function mesh(cols: number, rows: number, surface: (u: number, v: number) => Point) {
        const first = points.length
        for (let i = 0; i <= rows; i++) {
            for (let j = 0; j < cols; j++) {
                points.push(surface(j * 2 * Math.PI / cols, i / rows))
                if (!i) continue
                const a = first + i * cols + j
                const b = first + i * cols + (j + 1) % cols
                faces.push([a - cols, b - cols, b, a])
            }
        }
    }

    function oval(x: number, y: number, z: number, w: number, h: number, d: number, n: number) {
        mesh(n * 2, n, (u, v) => {
            const r = Math.sin(v * Math.PI)
            return [x + w * r * Math.cos(u), y - h * Math.cos(v * Math.PI), z + d * r * Math.sin(u)]
        })
    }

    oval(0, 5, 0, 90, 62, 68, 13)
    for (const side of [-1, 1]) {
        const x = side * 44
        oval(x, -44, 13, 37, 39, 38, 9)
        // Concentric rings on the bulging eye leave a clear black pupil.
        const rings = [[0, 26], [13, 25], [16, 23], [22, 18], [26, 12], [27, 0]]
        const first = faces.length
        mesh(24, rings.length - 1, (u, v) => {
            const [r, z] = rings[Math.round(v * (rings.length - 1))]
            return [x + r * Math.cos(u), -45 + r * Math.sin(u), 40 + z]
        })
        faces.slice(first, first + 24).forEach(face => pupils.add(face))
        oval(x - 5, -51, 66, 3, 3, 2, 4)
        mesh(12, 6, (u, v) => [
            side * (4 + 39 * v),
            72 + (5 + 17 * v) * Math.cos(u),
            32 + (4 + 6 * v) * Math.sin(u) - 7 * v,
        ])
    }
    oval(0, 72, 33, 10, 10, 9, 5)
    return { points, faces, pupils }
}

function animate(ctx: CanvasRenderingContext2D) {
    const { points, faces, pupils } = portrait()
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
    let frame = 0
    const start = performance.now()
    function paint(now: number) {
        const t = (now - start) / 1000
        const yaw = -0.37 - 0.29 * Math.sin(t * 0.54)
        const c = Math.cos(yaw), s = Math.sin(yaw)
        const tilt = -0.095 + 0.04 * Math.sin(t * 0.83)
        const a = Math.cos(tilt), b = Math.sin(tilt)
        const screen = points.map(([x, y, z]) => {
            const u = x * c + z * s
            return [114 + u * a - y * b, 98 + y * a + u * b, z * c - x * s]
        })
        // Draw distant patches first so the far side of the mesh stays hidden.
        const patches = faces.map(face => ({
            face, depth: face.reduce((sum, i) => sum + screen[i][2], 0),
        }))
        patches.sort((l, r) => l.depth - r.depth)
        ctx.fillStyle = 'black'
        ctx.fillRect(0, 0, 216, 208)
        ctx.strokeStyle = '#50db80'
        ctx.lineWidth = 0.72
        for (const { face } of patches) {
            ctx.beginPath()
            for (const i of face) ctx.lineTo(screen[i][0], screen[i][1])
            ctx.closePath()
            ctx.fill()
            if (!pupils.has(face)) ctx.stroke()
        }
        if (!reduced.matches) frame = requestAnimationFrame(paint)
    }
    function update() {
        cancelAnimationFrame(frame)
        paint(reduced.matches ? start : performance.now())
    }
    update()
    reduced.addEventListener('change', update)
    return () => {
        reduced.removeEventListener('change', update)
        cancelAnimationFrame(frame)
    }
}

function Portrait({ anchor, close }: { anchor: RefObject<HTMLButtonElement | null>, close: () => void }) {
    const panel = useRef<HTMLElement>(null)
    const canvas = useRef<HTMLCanvasElement>(null)
    useLayoutEffect(() => {
        const viewport = window.visualViewport
        const position = () => {
            const box = anchor.current!.getBoundingClientRect()
            const el = panel.current!
            const x = viewport?.offsetLeft ?? 0, y = viewport?.offsetTop ?? 0
            const width = viewport?.width ?? window.innerWidth
            const height = viewport?.height ?? window.innerHeight
            el.style.width = Math.min(228, width * 0.56, Math.max(100, height - 108)) + 'px'
            el.style.left = Math.max(x + 5, Math.min(box.left + (box.width - el.offsetWidth) / 2,
                x + width - el.offsetWidth - 5)) + 'px'
            el.style.top = Math.max(y + 5, Math.min(box.bottom + 5, y + height - el.offsetHeight - 5)) + 'px'
        }
        position()
        window.addEventListener('resize', position)
        viewport?.addEventListener('resize', position)
        viewport?.addEventListener('scroll', position)
        return () => {
            window.removeEventListener('resize', position)
            viewport?.removeEventListener('resize', position)
            viewport?.removeEventListener('scroll', position)
        }
    }, [anchor])
    useEffect(() => {
        const ctx = canvas.current!.getContext('2d')
        if (!ctx) return
        ctx.setTransform(2, 0, 0, 2, 0, 0)
        return animate(ctx)
    }, [])
    return createPortal(<aside ref={panel} className="win98" aria-label="Пеппа" style={{ zIndex: 7 }}>
        <header>Пеппа<button type="button" aria-label="Закрыть Пеппу" onClick={close}>×</button></header>
        <canvas ref={canvas} width="432" height="416" role="img" aria-label="Каркасная модель Пеппы"
            style={{ display: 'block', width: '100%', background: 'black' }} />
    </aside>, document.body)
}

export default function Peppa() {
    const [open, setOpen] = useState(false)
    const anchor = useRef<HTMLButtonElement>(null)
    return <>
        <button ref={anchor} type="button" className="peppa-button" title="Пеппа" aria-label="Пеппа"
            aria-expanded={open} onMouseDown={event => event.preventDefault()} onClick={() => setOpen(true)}>
            <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
                <path d="M8 1 14.5 4.5V11.5L8 15 1.5 11.5V4.5ZM1.5 4.5 8 8 14.5 4.5M8 8V15"
                    stroke="currentColor" strokeWidth="1.5" fill="none" strokeLinejoin="round" />
            </svg>
        </button>
        {open && <Portrait anchor={anchor} close={() => setOpen(false)} />}
    </>
}
