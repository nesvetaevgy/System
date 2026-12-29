import { checkSession, csrfToken } from '../../session'
import { Graph, Pk } from '../../types'
import { Change, Removal, Source, ThemeProposal } from './preview'

export interface DiaryReport {
    tables: Source[]
    warnings: string[]
}

export interface DiaryStatus extends DiaryReport {
    status: 'busy' | 'ready' | 'error'
    message: string
}

export interface SavedChange {
    lesson: Pk
    graph: Pk
    weight?: number
    label: string
    scores: Graph['fields']['scores']
}

export interface NewLesson {
    lesson: Pk
    group: Pk
    subject: Pk
    date: string
    quarter: number
    theme?: string
}

export async function diaryRequest<T>(
    session: string,
    action: string,
    changes?: Change[],
    lessons?: NewLesson[],
    themes?: ThemeProposal[],
    removals?: Removal[],
    tasks?: { lesson: Pk, group: Pk, subject: Pk, date: string, token: string, before?: string }[],
): Promise<T> {
    const response = await fetch('/interface/dnevnik', {
        method: 'POST',
        cache: 'no-store',
        redirect: 'error',
        keepalive: action === 'close',
        headers: { 'Content-Type': 'application/json', 'X-Diary-Session': session, 'X-CSRFToken': csrfToken() },
        body: JSON.stringify({ action, changes, lessons, themes, removals, tasks }),
    })
    checkSession(response.status)
    if (!response.headers.get('content-type')?.includes('application/json')) {
        throw new Error('Сервер журнала временно недоступен. Повторите загрузку.')
    }
    const data = await response.json()
    if (!response.ok || !data.ok) throw new Error(data.error || 'Ошибка чтения Дневник.ру.')
    return data.result
}
