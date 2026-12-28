import { ReactNode, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import './Window98.css'

export function Window98({ title, children, cancel, anchor }: {
    title: string
    children: ReactNode
    cancel: () => void
    anchor?: HTMLElement
}) {
    const ref = useRef<HTMLDialogElement>(null)
    useLayoutEffect(() => {
        const dialog = ref.current!
        const position = () => {
            if (!anchor) return
            const box = anchor.getBoundingClientRect()
            const { offsetWidth: width, offsetHeight: height } = dialog
            const top = box.bottom + height + 10 <= window.innerHeight ? box.bottom + 2 : box.top - height - 2
            if (window.innerWidth <= 600 || top < 8) {
                dialog.style.cssText = ''
                return
            }
            dialog.style.margin = '0'
            dialog.style.top = top + 'px'
            dialog.style.left = Math.max(8, Math.min(box.left, window.innerWidth - width - 8)) + 'px'
        }
        dialog.showModal()
        position()
        dialog.querySelector<HTMLElement>('[data-initial]')?.focus()
        window.addEventListener('resize', position)
        return () => {
            window.removeEventListener('resize', position)
            dialog.close()
        }
    }, [anchor])

    return createPortal(<dialog className={'win98 ' + (anchor ? 'calendar98' : 'confirm98')}
        ref={ref} aria-label={title} onCancel={event => { event.preventDefault(); cancel() }}
        onClick={event => {
            if (event.target !== event.currentTarget) return
            const box = event.currentTarget.getBoundingClientRect()
            if (event.clientX < box.left || event.clientX > box.right ||
                event.clientY < box.top || event.clientY > box.bottom) cancel()
        }}>
        <header>{title}<button type="button" aria-label="Закрыть" onClick={cancel}>×</button></header>
        {children}
    </dialog>, document.body)
}

export function useConfirmation() {
    const [question, setQuestion] = useState<{ message: string, resolve: (value: boolean) => void }>()
    function ask(message: string) {
        return new Promise<boolean>(resolve => setQuestion({ message, resolve }))
    }
    function answer(value: boolean) {
        setQuestion(undefined)
        question?.resolve(value)
    }
    const confirmation = question && <Window98 title="Подтверждение удаления" cancel={() => answer(false)}>
        <div className="win98-message"><span aria-hidden="true">?</span>{question.message}</div>
        <footer>
            <button type="button" onClick={() => answer(true)}>Удалить</button>
            <button type="button" data-initial onClick={() => answer(false)}>Отмена</button>
        </footer>
    </Window98>
    return { ask, confirmation }
}
