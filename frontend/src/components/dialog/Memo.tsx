import axios from 'axios'
import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { memoDraft, memoText } from './memoDraft'
import { useJournal } from '../../useJournal'
import { File, Pk } from '../../types'
import { fetchPost } from '../../utils'
import './Memo.css'

type Draft = ReturnType<typeof memoDraft>

export function Memo({ initial, close, lessonPk }: { initial: Draft, close: () => void, lessonPk: Pk }) {
    const { setAllFiles, setAllLessons } = useJournal()
    const saved = useRef<{ text: string, blob: Blob } | null>(null)
    const ref = useRef<HTMLDialogElement>(null)
    const draft = initial
    const [busy, setBusy] = useState(false)
    const [failed, setFailed] = useState(false)
    const { recipient, school, director, title, date, signature } = draft
    const [reasons, setReasons] = useState(() => draft.pupils.map(row => row.reason))
    const text = memoText(draft, reasons)
    useEffect(() => {
        ref.current?.showModal()
    }, [])

    async function download() {
        setBusy(true)
        setFailed(false)
        try {
            const reviewed = { recipient, school, director, title, date, signature,
                body: text.trim() }
            const name = 'Докладная ' + date + '.docx'
            if (saved.current?.text !== text) {
                const response = await axios.post<Blob>('/interface/memo_docx', new URLSearchParams(reviewed), {
                    responseType: 'blob',
                })
                const data = new FormData()
                data.append('lesson_pk', String(lessonPk))
                data.append('file_0', response.data, name)
                const [file] = await fetchPost<File[]>('upload_lesson_files', data)
                setAllFiles(current => ({ ...current, [file.pk]: file.fields }))
                setAllLessons(current => current.map(item => item.pk !== lessonPk ? item : {
                    ...item, fields: { ...item.fields, files_pk: [...item.fields.files_pk, file.pk] },
                }))
                saved.current = { text, blob: response.data }
            }
            const link = document.createElement('a')
            link.href = URL.createObjectURL(saved.current.blob)
            link.download = name
            link.click()
            window.setTimeout(() => URL.revokeObjectURL(link.href), 30000)
        } catch {
            setFailed(true)
        } finally {
            setBusy(false)
        }
    }

    const address = <><header>{recipient}<br />{school}<br />{director}</header><h2>{title}</h2></>
    const footer = <footer><span>{date}</span><span>____________　{signature}</span></footer>

    return <>
        <dialog className="memo" ref={ref} aria-label="Черновик докладной" onCancel={close}>
            <article className="memo-page">
                {address}
                <p>{draft.intro}</p>
                <p>{draft.context}</p>
                {draft.pupils.map(({ pk, name }, index) => <label key={pk} className="memo-pupil">
                    {name}
                    <textarea className="memo-reason" rows={2} placeholder="Причина"
                        aria-label={`Причина — ${name}`} value={reasons[index]} disabled={busy}
                        onChange={event => {
                            const value = event.currentTarget.value
                            setReasons(previous => previous.map((reason, i) => i === index ? value : reason))
                        }} />
                </label>)}
                {footer}
            </article>
            {failed && <p role="alert">Не удалось создать файл. Повторите попытку.</p>}
            <div className="memo-actions">
                <button type="button" className="button" onClick={close}>Закрыть</button>
                <button type="button" className="button" disabled={busy} onClick={download}>Скачать DOCX</button>
                <button type="button" className="button selected" onClick={() => window.print()}>Печать</button>
            </div>
        </dialog>
        {createPortal(<article className="memo-page memo-print" aria-hidden="true">
            {address}
            <p>{text}</p>
            {footer}
        </article>, document.body)}
    </>
}
