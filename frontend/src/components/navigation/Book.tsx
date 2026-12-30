import { useEffect, useRef, useState } from 'react'
import { Window98 } from '../dialog/Window98'

type Point = [number, number]

function draw(ctx: CanvasRenderingContext2D, angle: number) {
    const c = Math.cos(angle), s = Math.sin(angle)
    function path(points: Point[], height: number, solid = false) {
        ctx.beginPath()
        for (const [x, z] of points) {
            ctx.lineTo(180 + x * c - z * s, 144 + (x * s + z * c) * 0.63 - height * 0.78)
        }
        if (solid) {
            ctx.closePath()
            ctx.fill()
        }
        ctx.stroke()
    }
    function rectangle(left: number, right: number, end: number): Point[] {
        return [[left, -end], [right, -end], [right, end], [left, end], [left, -end]]
    }
    // Stack opaque contours from the lower cover up, hiding the far edges.
    function layer(outline: Point[], bottom: number, top: number) {
        path(outline, bottom, true)
        for (const [x, z] of outline) {
            const u = 180 + x * c - z * s
            const v = 144 + (x * s + z * c) * 0.63
            ctx.beginPath()
            ctx.moveTo(u, v - bottom * 0.78)
            ctx.lineTo(u, v - top * 0.78)
            ctx.stroke()
        }
        path(outline, top, true)
    }

    ctx.fillStyle = 'black'
    ctx.fillRect(0, 0, 360, 288)
    ctx.strokeStyle = '#55df87'
    ctx.lineWidth = 1.25
    const cover = rectangle(-81, 81, 112)
    layer(cover, -24, -19)
    ctx.strokeStyle = '#319960'
    ctx.lineWidth = 0.9
    for (let i = 0; i < 10; i++) {
        const spine = -81 - 5 * Math.sin(Math.PI * (i + 0.5) / 10)
        const pages: Point[] = [[spine, -112], [-69, -112], [-69, -105], [75, -105],
            [75, 105], [-69, 105], [-69, 112], [spine, 112]]
        const y = -19 + i * 3.8
        layer(pages, y, y + 3.8)
    }
    ctx.lineWidth = 1.25
    ctx.strokeStyle = '#55df87'
    layer(cover, 19, 24)
    path([[-67, -112], [-67, 112]], 24)
    path([[-63, -112], [-63, 112]], 24)
    path(rectangle(-53, 71, 101), 24)
    ctx.lineWidth = 0.8
    path(rectangle(-49, 67, 97), 24)
    path([[9, -31], [32, 0], [9, 31], [-14, 0], [9, -31]], 24)
    path([[9, -31], [9, 31]], 24)
    path([[-14, 0], [32, 0]], 24)
}

function Model() {
    const canvas = useRef<HTMLCanvasElement>(null)
    useEffect(() => {
        const ctx = canvas.current!.getContext('2d')
        if (!ctx) return
        ctx.setTransform(2, 0, 0, 2, 0, 0)
        const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
        let frame = 0
        const start = performance.now()
        function paint(now: number) {
            draw(ctx!, 0.58 + (now - start) * Math.PI / 14000)
            frame = requestAnimationFrame(paint)
        }
        function update() {
            cancelAnimationFrame(frame)
            if (reduced.matches) draw(ctx!, 0.58)
            else paint(performance.now())
        }
        update()
        reduced.addEventListener('change', update)
        return () => {
            reduced.removeEventListener('change', update)
            cancelAnimationFrame(frame)
        }
    }, [])
    return <canvas ref={canvas} width="720" height="576" role="img" aria-label="Каркасная модель книги"
        style={{ display: 'block', width: '100%', height: 'auto', maxHeight: 'calc(100dvh - 70px)',
            objectFit: 'contain', background: 'black' }} />
}

export default function Book() {
    const [open, setOpen] = useState(false)
    return <>
        <button type="button" className="book-button" title="Книга в 3D" aria-label="Книга в 3D"
            aria-haspopup="dialog" onClick={() => setOpen(true)}>
            <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
                <path d="M8 1 14.5 4.5V11.5L8 15 1.5 11.5V4.5ZM1.5 4.5 8 8 14.5 4.5M8 8V15"
                    stroke="currentColor" strokeWidth="1.5" fill="none" strokeLinejoin="round" />
            </svg>
        </button>
        {open && <Window98 title="Книга в 3D" cancel={() => setOpen(false)}><Model /></Window98>}
    </>
}
