import { useEffect, useRef, useState } from 'react'

interface CameraProps {
    title: string
    student: string
    count: number
    processing: number
    warning: string
    notice: string
    busy: boolean
    retry?: () => void
    upload: (image: File) => Promise<boolean>
    finish: () => void
    review: () => void
}

export function PaperCamera(props: CameraProps) {
    const video = useRef<HTMLVideoElement>(null)
    const [attempt, retry] = useState(0)
    const [ready, setReady] = useState(false)
    const [error, fail] = useState('')
    const [saving, save] = useState(false)
    const [visible, show] = useState(!document.hidden)
    const [flash, animate] = useState(0)
    const locked = props.busy || saving
    useEffect(() => {
        const visibility = () => show(!document.hidden)
        const hide = () => show(false)
        document.addEventListener('visibilitychange', visibility)
        window.addEventListener('pagehide', hide)
        window.addEventListener('pageshow', visibility)
        return () => {
            document.removeEventListener('visibilitychange', visibility)
            window.removeEventListener('pagehide', hide)
            window.removeEventListener('pageshow', visibility)
        }
    }, [])
    useEffect(() => {
        const player = video.current
        if (!visible || !player) return
        let active = true
        let stream: MediaStream | undefined
        function stop() {
            stream?.getTracks().forEach(track => track.stop())
        }
        async function connect(player: HTMLVideoElement) {
            setReady(false)
            fail('')
            try {
                stream = await navigator.mediaDevices.getUserMedia({
                    video: { facingMode: { ideal: 'environment' }, width: { ideal: 2560 }, height: { ideal: 1920 } },
                    audio: false,
                })
                if (!active) return stop()
                const track = stream.getVideoTracks()[0]
                track.onended = () => {
                    if (!active) return
                    setReady(false)
                    fail('Камера отключена. Повторите подключение или загрузите фото.')
                }
                player.srcObject = stream
                await player.play()
                if (active && track.readyState === 'live') setReady(true)
            } catch (e) {
                stop()
                if (active) fail(e instanceof DOMException && e.name === 'NotAllowedError'
                    ? 'Нет доступа к камере. Разрешите доступ в браузере или загрузите фото.'
                    : 'Не удалось открыть камеру. Закройте другие приложения камеры или загрузите фото.')
            }
        }
        connect(player)
        return () => {
            active = false
            stop()
            player.srcObject = null
        }
    }, [attempt, visible])

    async function shoot() {
        const player = video.current
        if (locked || !ready || !player?.videoWidth || !player.videoHeight) return
        save(true)
        fail('')
        animate(n => n + 1)
        try {
            const canvas = document.createElement('canvas')
            const scale = Math.min(1, 2400 / Math.max(player.videoWidth, player.videoHeight))
            canvas.width = Math.round(player.videoWidth * scale)
            canvas.height = Math.round(player.videoHeight * scale)
            const context = canvas.getContext('2d')
            if (!context) throw Error()
            context.drawImage(player, 0, 0, canvas.width, canvas.height)
            const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/jpeg', .95))
            if (!blob) throw Error()
            await props.upload(new File([blob], 'page.jpg', { type: blob.type }))
        } catch {
            fail('Кадр не сохранён. Повторите снимок.')
        } finally {
            save(false)
        }
    }

    return <section className="paper-camera" aria-label="Съёмка работы">
        <video ref={video} autoPlay muted playsInline aria-label="Видоискатель" />
        {!!flash && <i key={flash} aria-hidden="true" />}
        <header><div>{props.title}<br />{props.student}</div><strong>Стр. {props.count + 1}</strong></header>
        <div className="camera-controls">
            <div role="status">
                {error || (!ready && 'Открываем камеру…')}
                {props.notice && <p>{props.notice}</p>}
                {locked ? <p>Сохраняем снимок…</p> : props.processing > 0 ?
                    <p>Обработка и распознавание · {props.processing}</p> :
                    props.count > 0 && <p>Сохранено · {props.count}. Сверьте текст по сканам.</p>}
            </div>
            {props.warning && <button disabled={locked} onClick={props.review}>{props.warning} · Проверить</button>}
            {error && <button onClick={() => retry(n => n + 1)}>Повторить подключение</button>}
            {props.retry && <button disabled={locked} onClick={props.retry}>Повторить загрузку</button>}
            <div className="camera-actions">
                <label className="paper-shot">Загрузить фото<input disabled={locked} type="file"
                    accept="image/jpeg,image/png,image/webp" onChange={e => {
                        const file = e.target.files?.[0]
                        if (file) props.upload(file)
                        e.target.value = ''
                    }} /></label>
                <button className="shutter" disabled={!visible || !ready || locked} aria-label="Снять страницу" onClick={shoot}>
                    <svg viewBox="0 0 32 32" width="36" height="36" aria-hidden="true">
                        <path fill="currentColor" d="M2 9h7l3-4h8l3 4h7v18H2z" />
                        <circle cx="16" cy="17" r="6" fill="white" stroke="black" strokeWidth="2" />
                        <rect x="24" y="11" width="4" height="2" fill="white" />
                    </svg>
                </button>
                <button disabled={locked} onClick={props.finish}>Закончить</button>
            </div>
        </div>
    </section>
}
