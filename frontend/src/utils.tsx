import axios from 'axios'
import { Answer } from './types'

export async function fetchGet<Result>(method: string): Promise<Result> {
    const answer = await axios.get<Answer<Result>>(`/interface/${method}`)
    return answer.data.result
}

// A blur can save attendance just before a click creates another column.
const pending = new Map<number, Promise<unknown>>()

export async function finishEdits() {
    while (pending.size) await Promise.all(Array.from(pending.values()))
}

export function fetchPost<Result>(
    method: string,
    data: FormData | Record<string, unknown>,
): Promise<Result> {
    const lessonPk = Number(data instanceof FormData ? data.get('lesson_pk') : data.lesson_pk)

    async function send() {
        const url = `/interface/${method}`
        const answer = method === 'change_penalty' || method === 'import_yandex'
            ? await axios.post<Answer<Result>>(url, data, { xsrfCookieName: 'csrftoken', xsrfHeaderName: 'X-CSRFToken' })
            : await axios.post<Answer<Result>>(url, data)
        return answer.data.result
    }

    const request = lessonPk
        ? (pending.get(lessonPk) ?? Promise.resolve()).then(send, send)
        : send()

    if (lessonPk) pending.set(lessonPk, request)

    function clear() {
        if (pending.get(lessonPk) === request) pending.delete(lessonPk)
    }

    request.then(clear, () => {
        clear()
        window.alert('Изменение не сохранено. Проверьте соединение и обновите журнал.')
    })
    return request
}

const dateFormat = new Intl.DateTimeFormat('ru-RU', { day: '2-digit', month: '2-digit', timeZone: 'UTC' })

export function formatDate(date: Date): string {
    return dateFormat.format(date)
}

export function isToday(date: Date): boolean {
    const now = new Date()
    return date.getTime() === Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())
}
