import { schoolYear } from '../../journalSelectors'
import { ApiLesson, parseLesson } from '../../lessons'
import { isLocal } from '../../session'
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
import { Change, preview, ThemeProposal } from './preview'

type Selection = { subjectPk: Pk, classPk: Pk, year: number, period: string }

export function useReview(selection: Selection) {
    const journal = useJournal()
    const { setAllGraphs, setAllLessons } = journal
    const session = useRef('')
    const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
    const [report, setReport] = useState<DiaryReport>()
    const [message, setMessage] = useState('')
    const [busy, setBusy] = useState(false)
    const [applying, setApplying] = useState(false)
    const [manual, setManual] = useState<Set<string>>(new Set())
    const [checked, setChecked] = useState<Set<number>>(new Set())
    const [skipped, setSkipped] = useState<Set<number>>(new Set())
    const [kept, setKept] = useState<Set<number>>(new Set())
    const [excludedTasks, setExcludedTasks] = useState<Set<string>>(new Set())
    const [originalGraphs, setOriginalGraphs] = useState<Set<number>>(new Set())
    const creating = useRef(new Map<string, Promise<number>>())

    const plan = useMemo(
        () => preview(report?.tables ?? [], journal, {}),
        [report, journal],
    )

    // The confirmation must never include lessons outside the visible table.
    const missing = useMemo(() => plan.missing.filter(({ fields }) =>
        fields.class_pk === selection.classPk && fields.subject_pk === selection.subjectPk &&
        schoolYear(fields.date) === selection.year &&
        (selection.period === `q${fields.quarter}` || selection.period === `s${Math.ceil(fields.quarter / 2)}`)
    ).sort((a, b) => a.fields.date.getTime() - b.fields.date.getTime()), [plan, selection])
    const pending = useMemo(() => missing.filter(item => checked.has(item.pk)), [missing, checked])
    const visible = useMemo(() => new Set([...journal.allLessons, ...pending].filter(({ fields }) =>
        schoolYear(fields.date) === selection.year &&
        (selection.period === `q${fields.quarter}` || selection.period === `s${Math.ceil(fields.quarter / 2)}`)
    ).map(lesson => lesson.pk)), [journal.allLessons, selection, pending])
    const changes = useMemo(() => plan.changes
        .filter(change => change.group === selection.classPk && change.subject === selection.subjectPk
            && visible.has(change.lesson))
        .map(change => ({
            ...change,
            cells: change.cells.filter(cell =>
                !manual.has(`${change.lesson}:${change.label}:${cell.student}`)),
        }))
        .filter(change => change.cells.length || change.graph === null),
    [manual, plan, selection, visible])

    const themes = plan.themes.filter(item => item.group === selection.classPk &&
        item.subject === selection.subjectPk && visible.has(item.lesson))
    const selectedThemes = themes.filter(item => !skipped.has(item.lesson))
    const tasks = plan.tasks.filter(item => item.group === selection.classPk &&
        item.subject === selection.subjectPk && visible.has(item.lesson))
    const selectedTasks = tasks.filter(item => !excludedTasks.has(item.token))
    const removals = report?.warnings?.length ? [] : plan.removals.filter(item =>
        item.group === selection.classPk && item.subject === selection.subjectPk &&
        visible.has(item.lesson) && originalGraphs.has(item.graph))
    const selectedRemovals = removals.filter(item => !kept.has(item.graph))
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
        if (!isLocal()) {
            setMessage('Для подключения откройте журнал на http://127.0.0.1/.')
            return
        }
        const id = session.current ||= crypto.randomUUID()
        setBusy(true)
        setReport(undefined)
        setChecked(new Set())
        setSkipped(new Set())
        setKept(new Set())
        setExcludedTasks(new Set())
        setOriginalGraphs(new Set(Object.keys(journal.allGraphs).map(Number)))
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

        finishEdits().then(() => {
            if (session.current === id) refresh('sync')
        }).catch(() => {
            if (session.current !== id) return
            setMessage('Сначала сохраните ручные изменения.')
            setBusy(false)
        })
    }

    const merge = useCallback((saved: SavedChange[], created: ApiLesson[] = [], topics: ThemeProposal[] = [],
        removed: Pk[] = []) => {
        const deleted = new Set(removed)
        const byLesson = new Map(topics.map(item => [item.lesson, item]))
        const additions = new Map<number, number[]>()
        for (const item of saved) {
            if (!additions.has(item.lesson)) additions.set(item.lesson, [])
            additions.get(item.lesson)!.push(item.graph)
        }
        setAllGraphs(current => {
            const next: Graphs = { ...current }
            removed.forEach(pk => { delete next[pk] })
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
        setAllLessons(current => [...current, ...created.map(parseLesson)].map(lesson => {
            const add = additions.get(lesson.pk)?.filter(pk => !lesson.fields.graphs_pk.includes(pk))
            const proposal = byLesson.get(lesson.pk)
            const prune = deleted.size && lesson.fields.graphs_pk.some(pk => deleted.has(pk))
            if (!add?.length && !proposal && !prune) return lesson
            const fields = { ...lesson.fields }
            if (prune) fields.graphs_pk = fields.graphs_pk.filter(pk => !deleted.has(pk))
            if (add?.length) fields.graphs_pk = [...fields.graphs_pk, ...add]
            if (proposal && fields.theme === proposal.before) fields.theme = proposal.theme
            return { ...lesson, fields }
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
        if ((!selected.length && !pending.length && !selectedThemes.length && !selectedRemovals.length &&
            !selectedTasks.length) || applying || busy) return
        setApplying(true)
        try {
            await finishEdits()
            const lessons = pending.map(({ pk, fields }) => ({
                lesson: pk, group: fields.class_pk, subject: fields.subject_pk,
                date: fields.date.toISOString().slice(0, 10), quarter: fields.quarter,
                theme: fields.theme || undefined,
            }))
            type Updated = { homework: string, files: Record<number, string> }
            const saved = await diaryRequest<SavedChange[] | { lessons: ApiLesson[], changes: SavedChange[],
                removed: Pk[], tasks?: Record<number, Updated>, failed?: number }>(
                session.current, 'apply', selected, lessons.length ? lessons : undefined,
                selectedThemes.length ? selectedThemes : undefined,
                selectedRemovals.length ? selectedRemovals : undefined,
                selectedTasks.length ? selectedTasks.map(({ lesson, group, subject, date, token, before }) =>
                    ({ lesson, group, subject, date, token, before })) : undefined,
            )
            if (Array.isArray(saved)) merge(saved)
            else {
                merge(saved.changes, saved.lessons, selectedThemes, saved.removed)
                const updates = saved.tasks
                if (updates) {
                    journal.setAllFiles(current => {
                        const next = { ...current }
                        for (const task of Object.values(updates)) {
                            for (const [id, file] of Object.entries(task.files)) next[Number(id)] = { file }
                        }
                        return next
                    })
                    setAllLessons(current => current.map(item => {
                        const task = updates[item.pk]
                        return task ? { ...item, fields: { ...item.fields, homework: task.homework,
                            homework_files_pk: Object.keys(task.files).map(Number) } } : item
                    }))
                }
            }
            setReport(undefined)
            setMessage(!Array.isArray(saved) && saved.failed ? 'Часть файлов не сохранена.' : '')
            disconnect()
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
        journal, report, changes, selected, hints, missing, pending, checked, setChecked,
        themes, selectedThemes, skipped, setSkipped,
        tasks, selectedTasks, excludedTasks, setExcludedTasks,
        removals, selectedRemovals, kept, setKept,
        message, busy, applying, sync, confirm, cancel, createColumn, handled,
    }
}

const Diary = createContext<ReturnType<typeof useReview> | null>(null)

export function DiaryProvider({ children, subjectPk, classPk, year, period }: Selection & { children: ReactNode }) {
    const selection = useMemo(() => ({ subjectPk, classPk, year, period }), [subjectPk, classPk, year, period])
    const state = useReview(selection)
    return <Diary.Provider value={state}>{children}</Diary.Provider>
}

export function useDiary() {
    const state = useContext(Diary)
    if (!state) throw new Error('DiaryProvider is missing')
    return state
}
