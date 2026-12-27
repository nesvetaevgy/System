import axios from 'axios'
import { useEffect, useRef, useState } from 'react'

type Report = { status: 'ready', text: string, name: string }
    | { status: 'waiting' | 'idle' | 'closed' | 'error', message?: string }

async function request(action: 'start' | 'status' | 'cancel') {
    const key = 'journal.yandex.window'
    const owner = sessionStorage.getItem(key) || crypto.randomUUID()
    sessionStorage.setItem(key, owner)
    const result = await axios.post<Report>('/interface/yandex_export', { action }, {
        headers: { 'X-Export-Session': owner }, timeout: 10000,
        xsrfCookieName: 'csrftoken', xsrfHeaderName: 'X-CSRFToken',
    })
    return result.data
}

export function Download({ enabled, load, fail, waiting, setWaiting }: {
    enabled: boolean
    load: (text: string, name: string) => void
    fail: (message: string) => void
    waiting: boolean
    setWaiting: (waiting: boolean) => void
}) {
    const active = useRef(0)
    const [elapsed, setElapsed] = useState(false)
    function stop() {
        if (active.current) {
            active.current = 0
            request('cancel').catch(() => undefined)
        }
    }
    useEffect(() => stop, [])

    async function download() {
        const id = Date.now()
        active.current = id
        setElapsed(false)
        setWaiting(true)
        fail('')
        try {
            let result = await request('start')
            while (result.status === 'waiting' && id === active.current) {
                if (Date.now() - id > 10 * 60000) {
                    fail('Истекло время ожидания. Повторите загрузку или выберите CSV вручную.')
                    break
                }
                if (Date.now() - id > 3000) setElapsed(true)
                await new Promise(resolve => setTimeout(resolve, 900))
                if (id !== active.current) return
                result = await request('status')
            }
            if (id !== active.current || result.status === 'waiting') return
            if (result.status === 'ready') load(result.text, result.name)
            else fail(result.message || 'Окно Учебника закрыто. Повторите загрузку или выберите файл.')
        } catch {
            if (id === active.current) fail('Не удалось подключиться к Учебнику. Можно выбрать файл вручную.')
        } finally {
            if (id === active.current) {
                stop()
                setWaiting(false)
            }
        }
    }

    return <div className="csv-download">
        {waiting ? <>
            <span role="status">{elapsed
                ? 'Если нужно, войдите в открывшемся окне. Откройте «Журнал» нужного класса и периода. CSV загрузится автоматически.'
                : 'Ожидаем журнал Яндекс Учебника…'}</span>
            <button type="button" onClick={() => { stop(); setWaiting(false) }}>Отменить</button>
        </> : <button type="button" className="csv-save" disabled={!enabled} onClick={download}>
            Получить CSV из Учебника
        </button>}
    </div>
}
