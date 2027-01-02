import { useRef, useState } from 'react'
import { checkSession, csrfToken, isLocal } from '../../session'
import { finishEdits } from '../../utils'
import { Window98 } from '../dialog/Window98'

type Action = 'save' | 'preview' | 'restore'
type Preview = { date: string, ticket: string }

export default function Backups() {
    const [open, setOpen] = useState(false)
    return <>
        <button type="button" className="button backup-trigger file-action" onClick={() => setOpen(true)}>
            <svg viewBox="0 0 12 12" aria-hidden="true" shapeRendering="crispEdges">
                <path fill="currentColor" fillRule="evenodd" d="M0 1h12v4h-1v6H1V5H0zM1 2v1h10V2zM2 5v5h8V5zM4 6h4v1H4z" />
            </svg>
            Резервная копия
        </button>
        {open && <BackupDialog close={() => setOpen(false)} />}
    </>
}

function BackupDialog({ close }: { close: () => void }) {
    const picker = useRef<HTMLInputElement>(null)
    const [file, setFile] = useState<File>()
    const [preview, setPreview] = useState<Preview>()
    const [login, setLogin] = useState<Action>()
    const [busy, setBusy] = useState(false)
    const [error, setError] = useState('')

    async function run(action: Action, archive?: File, credentials?: FormData) {
        if (busy) return
        setBusy(true)
        setError('')
        try {
            await finishEdits()
            const post = async (url: string, body: FormData) => {
                const response = await fetch('/interface/' + url, {
                    method: 'POST', headers: { 'X-CSRFToken': csrfToken() }, body,
                })
                checkSession(response.status)
                if (!response.ok) {
                    const data = await response.json().catch(() => ({}))
                    if (data.login) setLogin(action)
                    throw new Error(data.error || 'Не удалось выполнить операцию. Проверьте размер архива и вход.')
                }
                return response
            }
            if (credentials) {
                await post('export_access', credentials)
                setLogin(undefined)
            }
            const body = new FormData()
            body.set('action', action)
            if (archive) body.set('archive', archive)
            if (preview && action === 'restore') body.set('ticket', preview.ticket)
            const response = await post('backup', body)
            if (action === 'save') {
                const link = document.createElement('a')
                link.href = URL.createObjectURL(await response.blob())
                link.download = response.headers.get('Content-Disposition')?.match(/journal-[\d_-]+\.zip/)?.[0] || 'journal.zip'
                link.click()
                setTimeout(() => URL.revokeObjectURL(link.href), 60000)
                close()
            } else if (action === 'preview') {
                setPreview(await response.json())
            } else {
                window.location.replace('/login/')
            }
        } catch (reason) {
            setError(reason instanceof Error ? reason.message : 'Проверьте соединение.')
        } finally { setBusy(false) }
    }

    return <Window98 title="Резервные копии" cancel={() => !busy && close()}>
        <form className="catalog-form backup-form" onSubmit={event => {
            event.preventDefault()
            if (login) run(login, file, new FormData(event.currentTarget))
        }}>
            {login ? <>
                <label>Имя пользователя<input required name="username" autoComplete="username" /></label>
                <label>Пароль<input required type="password" name="password" autoComplete="current-password" /></label>
                <button disabled={busy}>Войти в Django</button>
            </> : preview ? <>
                <div>Заменить все данные журнала и вложения копией от {new Date(preview.date).toLocaleString('ru-RU')}?</div>
                <div>Текущее состояние сохранится на компьютере. После замены потребуется войти заново.</div>
                <footer>
                    <button type="button" disabled={busy} onClick={() => run('restore', file)}>Заменить данные</button>
                    <button type="button" disabled={busy} onClick={close}>Отмена</button>
                </footer>
            </> : <>
                <div>ZIP содержит личные данные. Храните его в защищённом месте.</div>
                <button type="button" disabled={busy} onClick={() => run('save')}>Сохранить</button>
                {isLocal() && <>
                <button type="button" disabled={busy} onClick={() => picker.current?.click()}>Восстановить</button>
                <input hidden ref={picker} type="file" accept=".zip" aria-label="Архив журнала" onChange={event => {
                    const chosen = event.target.files?.[0]
                    event.target.value = ''
                    if (!chosen) return
                    if (chosen.size > 512 * 1024 ** 2) return setError('Допустимый размер архива до 512 МБ.')
                    setFile(chosen)
                    run('preview', chosen)
                }} />
                </>}
            </>}
            {busy && <div role="status">Подождите…</div>}
            {error && <div role="alert">{error}</div>}
        </form>
    </Window98>
}
