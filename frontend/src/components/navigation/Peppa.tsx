import { RefObject, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { animate } from './portrait'
import '../dialog/Window98.css'

function Portrait({ anchor, close }: { anchor: RefObject<HTMLButtonElement | null>, close: () => void }) {
    const panel = useRef<HTMLElement>(null)
    const canvas = useRef<HTMLCanvasElement>(null)
    useLayoutEffect(() => {
        const viewport = window.visualViewport
        const app = anchor.current!.closest<HTMLElement>('#app')!
        const navigation = anchor.current!.closest('nav')!
        const position = () => {
            const box = anchor.current!.getBoundingClientRect()
            const bounds = app.getBoundingClientRect()
            const el = panel.current!
            const x = viewport?.offsetLeft ?? 0, y = viewport?.offsetTop ?? 0
            const width = viewport?.width ?? window.innerWidth
            const height = viewport?.height ?? window.innerHeight
            const compact = app.querySelector('[data-universe]') && width < 640
            el.style.width = Math.min(compact ? 104 : 228, width * 0.42, bounds.width - 16, Math.max(100, height - 108)) + 'px'
            const size = el.getBoundingClientRect()
            app.style.setProperty('--portrait-space', size.width + 10 + 'px')
            app.style.setProperty('--portrait-height', box.bottom - bounds.top + size.height + 6 + 'px')
            const belowPanel = navigation.getBoundingClientRect().bottom + 5
            const right = Math.min(bounds.right - 8, x + width - 5)
            el.style.left = Math.max(x + 5, right - size.width) + 'px'
            const limit = y + height - size.height - 5
            const top = window.innerWidth > 960 && belowPanel <= limit ? belowPanel : box.bottom + 5
            el.style.top = Math.max(y + 5, Math.min(top, limit)) + 'px'
        }
        position()
        const observer = new MutationObserver(position)
        observer.observe(app, { subtree: true, attributes: true, attributeFilter: ['data-universe'] })
        window.addEventListener('resize', position)
        viewport?.addEventListener('resize', position)
        viewport?.addEventListener('scroll', position)
        return () => {
            observer.disconnect()
            app.style.removeProperty('--portrait-space')
            app.style.removeProperty('--portrait-height')
            window.removeEventListener('resize', position)
            viewport?.removeEventListener('resize', position)
            viewport?.removeEventListener('scroll', position)
        }
    }, [anchor])
    useEffect(() => {
        const ctx = canvas.current!.getContext('2d')
        if (!ctx) return
        return animate(ctx)
    }, [])
    return createPortal(<aside ref={panel} className="win98" aria-label="Пеппа" style={{ zIndex: 7 }}>
        <header>Пеппа<button type="button" aria-label="Закрыть Пеппу" onClick={close}>×</button></header>
        <canvas ref={canvas} width="324" height="312" role="button" aria-label="Танец Пеппы"
            title="Нажмите на Пеппу, чтобы включить или выключить танец" onMouseDown={event => event.preventDefault()}
            style={{ display: 'block', width: '100%', background: 'black' }} />
    </aside>, document.body)
}

export default function Peppa() {
    const [open, setOpen] = useState(false)
    const anchor = useRef<HTMLButtonElement>(null)
    return <>
        <button ref={anchor} type="button" className="peppa-button" title="Пеппа" aria-label="Пеппа"
            aria-expanded={open} onMouseDown={event => event.preventDefault()} onClick={() => setOpen(true)}>
            <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" shapeRendering="crispEdges">
                <path d="M1 1h3v1h1v1h6V2h1V1h3v1h1v4h-1v1h-1v2h1v3h-2v1h-1v1h-2v1H6v-1H4v-1H3v-1H1V9h1V7H1V6H0V2h1Z" />
                <path fill="#cbff00" d="M1 2h3v3H1zm11 0h3v3h-3zM3 5h2V4h6v1h2v5H3z" />
                <path fill="#faff95" d="M1 2h2v1H1zm11 0h2v1h-2zM5 4h6v1H5zM3 5h2v1H3z" />
                <path fill="#ffdfbd" d="M3 8h1V7h3V6h2v1h3v1h1v2h1v1h-2v2h-2v1H6v-1H4v-2H2v-1h1z" />
                <path d="M4 8h3v3H4zm5 0h3v3H9z" />
                <path fill="white" d="M4 8h1v1H4zm5 0h1v1H9z" />
            </svg>
        </button>
        {open && <Portrait anchor={anchor} close={() => setOpen(false)} />}
    </>
}
