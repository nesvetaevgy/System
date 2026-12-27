import {
    createContext,
    ReactNode,
    useCallback,
    useContext,
    useEffect,
    useMemo,
    useRef,
    useState,
} from 'react'
import { Graph, Graphs, Pk } from '../../types'
import { useJournal } from '../../useJournal'
import { fetchPost, finishEdits } from '../../utils'
import { diaryRequest, DiaryReport, DiaryStatus, SavedChange } from './diaryApi'
import { Change, preview } from './preview'

export function useReview(selection: { subjectPk: Pk, classPk: Pk }) {
    const journal = useJournal()
    const { setAllGraphs, setAllLessons } = journal
    const session = useRef('')
    const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
    const [report, setReport] = useState<DiaryReport>()
    const [message, setMessage] = useState('')
    const [busy, setBusy] = useState(false)
    const [applying, setApplying] = useState(false)
    const [manual, setManual] = useState<Set<string>>(new Set())
    const creating = useRef(new Map<string, Promise<number>>())

    const plan = useMemo(
        () => preview(report?.tables ?? [], journal, {}),
        [report, journal],
    )

    // Only the subject and class currently open in the journal are imported.
    const changes = useMemo(() => plan.changes
        .filter(change => change.group === selection.classPk && change.subject === selection.subjectPk)
        .map(change => ({
            ...change,
            cells: change.cells.filter(cell =>
                !manual.has(`${change.lesson}:${change.label}:${cell.student}`)),
        }))
        .filter(change => !change.graph || change.cells.length),
    [manual, plan, selection])

    const selected = changes

    const hints = useMemo(() => {
        const result = new Map<number, Change[]>()
        for (const change of selected) {
            if (!result.has(change.lesson)) result.set(change.lesson, [])
            result.get(change.lesson)!.push(change)
        }
        return result
    }, [selected])

    const disconnect = useCallback(() => {
        if (timer.current !== null) clearTimeout(timer.current)
        const id = session.current
        session.current = ''
        if (id) diaryRequest(id, 'close').catch(() => undefined)
    }, [])

    useEffect(() => {
        window.addEventListener('pagehide', disconnect)
        return () => {
            window.removeEventListener('pagehide', disconnect)
            disconnect()
        }
    }, [disconnect])

    function sync() {
        if (busy || applying) return
        if (!['127.0.0.1', 'localhost'].includes(window.location.hostname)) {
            setMessage('Для подключения откройте журнал на http://127.0.0.1/.')
            return
        }
        const id = session.current ||= crypto.randomUUID()
        setBusy(true)
        setReport(undefined)
        setManual(new Set())
        setMessage('Подключаемся к Дневник.ру…')

        async function refresh(action: string, retries = 0) {
            try {
                const data = await diaryRequest<DiaryStatus>(id, action)
                if (session.current !== id) return
                if (data.status === 'busy') {
                    setMessage(data.message)
                    timer.current = setTimeout(() => refresh('status'), 1000)
                    return
                }
                if (data.status === 'error') throw new Error(data.message)
                setManual(new Set())
                setReport(data)
                setMessage('')
                setBusy(false)
            } catch (error) {
                if (session.current !== id) return
                if (error instanceof TypeError && retries < 2) {
                    timer.current = setTimeout(() => refresh(action, retries + 1), 1500)
                    return
                }
                setMessage(error instanceof Error ? error.message : 'Ошибка загрузки.')
                setBusy(false)
            }
        }

        refresh('sync')
    }

    const merge = useCallback((saved: SavedChange[]) => {
        const additions = new Map<number, number[]>()
        for (const item of saved) {
            if (!additions.has(item.lesson)) additions.set(item.lesson, [])
            additions.get(item.lesson)!.push(item.graph)
        }
        setAllGraphs(current => {
            const next: Graphs = { ...current }
            for (const item of saved) {
                const graph = current[item.graph] ?? {
                    label: item.label,
                    weight: item.weight ?? 1,
                    files_pk: [],
                    note: '',
                    scores: {},
                }
                next[item.graph] = { ...graph, scores: { ...graph.scores, ...item.scores } }
            }
            return next
        })
        setAllLessons(current => current.map(lesson => {
            const add = additions.get(lesson.pk)?.filter(pk => !lesson.fields.graphs_pk.includes(pk))
            return add?.length
                ? {
                    ...lesson,
                    fields: { ...lesson.fields, graphs_pk: [...lesson.fields.graphs_pk, ...add] },
                }
                : lesson
        }))
    }, [setAllGraphs, setAllLessons])

    const createColumn = useCallback((lesson: number, label: string) => {
        const key = `${lesson}:${label}`
        const requests = creating.current
        const pending = requests.get(key)
        if (pending) return pending
        const job = fetchPost<Graph>('create_lesson_graph', { lesson_pk: lesson, graph_label: label })
            .then(graph => {
                merge([{ lesson, label, graph: graph.pk, weight: graph.fields.weight, scores: graph.fields.scores }])
                return graph.pk
            })
            .finally(() => requests.delete(key))
        requests.set(key, job)
        return job
    }, [merge])

    const handled = useCallback((lesson: number, label: string, student: number) => {
        setManual(previous => new Set(previous).add(`${lesson}:${label}:${student}`))
    }, [])

    async function confirm() {
        if (!selected.length || applying || busy) return
        setApplying(true)
        try {
            await finishEdits()
            const saved = await diaryRequest<SavedChange[]>(session.current, 'apply', selected)
            merge(saved)
            setMessage('Изменения сохранены в местном журнале.')
        } catch (error) {
            setMessage(error instanceof Error ? error.message : 'Не удалось сохранить изменения.')
        } finally {
            setApplying(false)
        }
    }

    function cancel() {
        disconnect()
        setReport(undefined)
        setMessage('')
        setBusy(false)
    }

    return {
        journal, report, changes, selected, hints,
        message, busy, applying, sync, confirm, cancel, createColumn, handled,
    }
}

const Diary = createContext<ReturnType<typeof useReview> | null>(null)

export function DiaryProvider({ children, subjectPk, classPk }: {
    children: ReactNode
    subjectPk: Pk
    classPk: Pk
}) {
    const selection = useMemo(() => ({ subjectPk, classPk }), [subjectPk, classPk])
    const state = useReview(selection)
    return <Diary.Provider value={state}>{children}</Diary.Provider>
}

export function useDiary() {
    const state = useContext(Diary)
    if (!state) throw new Error('DiaryProvider is missing')
    return state
}
