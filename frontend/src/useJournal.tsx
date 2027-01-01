import { createContext, ReactNode, useContext, useEffect, useRef, useState } from 'react'
import { ApiLesson, parseLesson } from './lessons'
import { Class, Files, Graphs, Lesson, Student, Subject } from './types'
import { fetchGet } from './utils'

export interface JournalSnapshot {
    scanner?: boolean
    allSubjects: Subject[]
    allClasses: Class[]
    allStudents: Student[]
    allLessons: ApiLesson[]
    allGraphs: Graphs
    allFiles: Files
}

export async function loadJournal() {
    const data = await fetchGet<JournalSnapshot>('get_journal')
    return { ...data, allLessons: data.allLessons.map(parseLesson) }
}

function useJournalState() {
    const [scanner, setScanner] = useState(false)
    const version = useRef(0)
    const [catalog, setCatalog] = useState<
        Pick<JournalSnapshot, 'allSubjects' | 'allClasses' | 'allStudents'>
    >()
    const [allLessons, setAllLessons] = useState<Lesson[]>([])
    const [allGraphs, setAllGraphs] = useState<Graphs>({})
    const [allFiles, setAllFiles] = useState<Files>({})
    const [failed, setFailed] = useState(false)

    useEffect(() => {
        let active = true
        let retry: ReturnType<typeof setTimeout>

        function load(attempt: number) {
            loadJournal()
                .then(({ allLessons, allGraphs, allFiles, allStudents, allSubjects, allClasses, scanner }) => {
                    if (!active) return
                    setScanner(!!scanner)
                    setAllLessons(allLessons)
                    setAllGraphs(allGraphs)
                    setAllFiles(allFiles)
                    setCatalog({ allStudents, allSubjects, allClasses })
                })
                .catch(() => {
                    if (!active) return
                    if (attempt < 2) retry = setTimeout(() => load(attempt + 1), 600 * (attempt + 1))
                    else setFailed(true)
                })
        }

        async function refreshCatalog() {
            const current = ++version.current
            try {
                const next = await fetchGet<NonNullable<typeof catalog>>('get_catalog')
                if (active && current === version.current && next?.allSubjects && next.allClasses && next.allStudents) {
                    setCatalog(previous => previous && JSON.stringify(previous) !== JSON.stringify(next) ? next : previous)
                }
            } catch {
                // Keep the open journal intact and retry on the next focus.
            }
        }

        load(0)
        window.addEventListener('focus', refreshCatalog)
        return () => {
            active = false
            window.removeEventListener('focus', refreshCatalog)
            clearTimeout(retry)
        }
    }, [])

    const journal = catalog && {
        scanner,
        ...catalog,
        replaceCatalog(next: NonNullable<typeof catalog>) {
            version.current++
            setCatalog(next)
        },
        allLessons,
        setAllLessons,
        allGraphs,
        setAllGraphs,
        allFiles,
        setAllFiles,
    }

    return { failed, journal }
}

const Journal = createContext<ReturnType<typeof useJournalState>['journal']>(undefined)

export function JournalProvider({ children }: { children: ReactNode }) {
    const { failed, journal } = useJournalState()

    if (failed) {
        return <div className="app-status" role="alert">
            <button type="button" className="status-button" onClick={() => window.location.reload()}>
                Не удалось загрузить журнал. Повторить
            </button>
        </div>
    }
    if (!journal) {
        return <div className="app-status" role="status">Загрузка журнала…</div>
    }
    return <Journal.Provider value={journal}>{children}</Journal.Provider>
}

export function useJournal() {
    const journal = useContext(Journal)
    if (!journal) throw new Error('JournalProvider is missing')
    return journal
}
