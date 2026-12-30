import { RefObject, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { animate } from './portrait'
import '../dialog/Window98.css'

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
        return animate(ctx)
    }, [])
    return createPortal(<aside ref={panel} className="win98" aria-label="Пеппа" style={{ zIndex: 7 }}>
        <header>Пеппа<button type="button" aria-label="Закрыть Пеппу" onClick={close}>×</button></header>
        <canvas ref={canvas} width="324" height="312" role="img" aria-label="Объёмный портрет Пеппы"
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
