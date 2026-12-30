import { frozen } from '../../freeze'
import { schoolYear, selectStudents } from '../../journalSelectors'
import { Class, Graphs, Lesson, Pk, Student, Subject } from '../../types'

interface Entry {
    name: string
    marks: string[]
    attendance: string
}

export interface Source {
    group: string
    subject: string
    roster?: string[]
    lessons: { date: string, label: string, theme?: string, rows: Entry[], assignment?: Assignment }[]
}

interface Assignment { token: string, text: string, names: string[] }
export interface TaskProposal extends Assignment { lesson: Pk, group: Pk, subject: Pk, date: string, before?: string }

function repairHomework(current: string, incoming: string) {
    const plain = current.replace(/[\u061c\u200b\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]/g, '')
    const cleaned = plain.replace(/\+\s*ДЗ\s+к\s+след(?:\.|ующему)\s*уроку/gi, '')
    return cleaned !== plain && (!cleaned.trim() || cleaned.trim() === incoming)
}

export interface Local {
    allClasses: Class[]
    allSubjects: Subject[]
    allLessons: Lesson[]
    allGraphs: Graphs
    allStudents: Student[]
}

export interface Change {
    lesson: Pk
    group: Pk
    subject: Pk
    date: string
    graph: Pk | null
    label: string
    cells: { student: Pk, before: string, value: string }[]
}

export interface Mapping {
    lesson?: number
    label?: string
}

export interface Removal {
    lesson: Pk
    group: Pk
    subject: Pk
    date: string
    graph: Pk
    label: string
    before: Record<Pk, string>
}

export interface UnresolvedChange {
    id: string
    title: string
    options: Lesson[]
    label?: string
    lesson?: Pk
}

export const labels = ['Р/У', 'ОТВ', 'П/Р', 'Р/Т', 'Д/Р', 'П Р', 'С/Р', 'К/Р', 'ВКР', 'ИК/Р']

const aliases: [RegExp, string][] = [
    [/домашн|д\/з|д\/р/i, 'Д/Р'],
    [/итог.{1,30}контрол|(?:^|[^А-ЯЁA-Z])ик\/?р(?![А-ЯЁA-Z])/i, 'ИК/Р'],
    [/входн.{1,30}контрол|(?:^|[^А-ЯЁA-Z])вк\/р/i, 'ВКР'],
    // К/Р must not match the tail of ИК/Р or ВК/Р handled above.
    [/контрольн|(?:^|[^А-ЯЁA-Z])к\/р/i, 'К/Р'],
    [/практическ|п\/р/i, 'П/Р'],
    [/самостоятельн|[сc]\/р/i, 'С/Р'],
    [/рабоч.{1,5}тетрад|р\/т/i, 'Р/Т'],
    [/ответ|опрос|отв$/i, 'ОТВ'],
    [/работа на уроке|классная работа|р\/у/i, 'Р/У'],
]

function graphLabel(value: string) {
    const parts = value.toUpperCase().split('·').map(part => part.trim())
    if (parts.includes('ИКР')) return 'ИК/Р'
    if (parts.includes('ВК/Р')) return 'ВКР'
    return labels.find(label => parts.includes(label))
        ?? aliases.find(([pattern]) => pattern.test(value))?.[1]
}

function normalize(value: string) {
    return value.toLowerCase().replace(/ё/g, 'е').replace(/[^а-яa-z0-9]+/g, ' ').trim()
}

function classKey(title: string) {
    return normalize(title).replace(/ /g, '').replace(/a/g, 'а').replace(/b/g, 'в')
}

function attendance(value: string) {
    if (/^[нпбдо-]$/i.test(value)) return value.toUpperCase()
    if (/^болел/i.test(value)) return 'Б'
    if (/^опоздал/i.test(value)) return 'О'
    if (/^(отсутствовал|пропуск)/i.test(value)) return 'Н'
    return ''
}

function applicable(label: string, value: string) {
    return label !== 'Д/Р' || !['Н', 'Д'].includes(value)
}

function isoDate(date: Date) {
    return date.toISOString().slice(0, 10)
}

function makeRoster(students: Student[]) {
    const names = new Map<string, Pk[]>()
    for (const { pk, fields } of students) {
        const name = normalize(`${fields.lastname} ${fields.firstname}`)
        if (!names.has(name)) names.set(name, [])
        names.get(name)!.push(pk)
    }
    function match(raw: string) {
        let name = normalize(raw).replace(/^\d+ /, '')
        const matches: Pk[] = []
        // A source may append a patronymic. Keep all matching prefixes to detect ambiguity.
        while (name) {
            matches.push(...(names.get(name) ?? []))
            const end = name.lastIndexOf(' ')
            if (end < 0) break
            name = name.slice(0, end)
        }
        return matches.length === 1 ? matches[0] : undefined
    }
    return { students, match, present: new Set<Pk>(), complete: false, ambiguous: false }
}

export interface ThemeProposal {
    lesson: Pk
    before: string
    group: Pk
    subject: Pk
    date: string
    theme: string
}

type PlannedLesson = {
    pk: Pk
    fields: Pick<Lesson['fields'], 'date' | 'quarter' | 'class_pk' | 'subject_pk' | 'graphs_pk' | 'theme'>
}

function quarterFor(day: Date, group: Pk, lessons: Lesson[]) {
    // Prefer the local class calendar when dates bracket this lesson.
    const peers = lessons.filter(({ fields }) =>
        fields.class_pk === group && schoolYear(fields.date) === schoolYear(day))
    const before = peers.filter(l => l.fields.date <= day).map(l => l.fields.quarter)
    const after = peers.filter(l => l.fields.date >= day).map(l => l.fields.quarter)
    const month = day.getUTCMonth() + 1
    const calendar = month >= 11 ? 2 : month >= 9 ? 1 : month <= 3 ? 3 : 4
    return Math.max(Math.max(1, ...before), Math.min(calendar, 4, ...after))
}

export function preview(tables: Source[], local: Local, mappings: Record<string, Mapping>) {
    const { allClasses, allSubjects, allStudents, allLessons, allGraphs } = local
    const warnings = new Set<string>()
    const unresolved: UnresolvedChange[] = []
    const changes: Change[] = []
    const missing: PlannedLesson[] = []
    const themes: ThemeProposal[] = []
    const tasks: TaskProposal[] = []
    const removals: Removal[] = []
    if (!tables.length) return { changes, warnings: [], unresolved, missing, themes, removals, tasks }
    const topics = new Map<Pk, Set<string>>()
    const proposals = new Map<string, PlannedLesson>()
    const rosters = new Map<string, ReturnType<typeof makeRoster>>()
    const byLesson = new Map<number, {
        lesson: PlannedLesson
        columns: Map<string, Map<Pk, Set<string>>>
        attendance: Map<Pk, Set<string>>
        roster: ReturnType<typeof makeRoster>
        complete: boolean
    }>()
    const byDate = new Map<string, Lesson[]>()
    const owners = new Map<Pk, number>()

    for (const lesson of allLessons) {
        for (const pk of lesson.fields.graphs_pk) owners.set(pk, (owners.get(pk) ?? 0) + 1)
        const key = isoDate(lesson.fields.date)
        if (!byDate.has(key)) byDate.set(key, [])
        byDate.get(key)!.push(lesson)
    }

    function propose(values: Map<Pk, Set<string>>, pk: Pk, value: string) {
        if (!values.has(pk)) values.set(pk, new Set())
        values.get(pk)!.add(value)
    }

    let sourceIndex = 0
    tables.forEach((table, tableIndex) => {
        const subjects = allSubjects.filter(subject =>
            ` ${normalize(table.subject)} `.includes(` ${normalize(subject.fields.title)} `),
        )
        const subject = subjects.length === 1 ? subjects[0] : undefined
        const group = classKey(table.group)
        const classes = allClasses.filter(schoolClass => {
            if (!subject?.fields.classes_pk.includes(schoolClass.pk)) return false
            const title = schoolClass.fields.title
            if (classKey(title) === group) return true
            return normalize(subject.fields.title) === 'математика'
                && classKey(title.replace(/\s*\(м\)\s*$/i, '')) === group
        })

        let roster: ReturnType<typeof makeRoster> | undefined
        if (classes.length === 1 && subject) {
            const key = `${classes[0].pk}:${subject.pk}`
            roster = rosters.get(key)
            if (!roster) {
                roster = makeRoster(selectStudents(allStudents, classes[0].pk, subject.pk))
                rosters.set(key, roster)
            }
            if (table.roster?.length) {
                roster.complete = true
                for (const name of table.roster) {
                    const pk = roster.match(name)
                    if (pk === undefined) roster.ambiguous = true
                    else roster.present.add(pk)
                }
            }
        }
        table.lessons.forEach((column, columnIndex) => {
            sourceIndex++
            const id = `${tableIndex}:${columnIndex}`
            const title = `${table.group} · ${table.subject} · ${column.date} · ${column.label}`
            const options = byDate.get(column.date) ?? []
            const matches = options.filter(lesson =>
                classes.length === 1
                && subjects.length === 1
                && lesson.fields.class_pk === classes[0].pk
                && lesson.fields.subject_pk === subjects[0].pk,
            )
            let lesson: PlannedLesson | undefined = mappings[id]?.lesson
                ? options.find(item => item.pk === mappings[id].lesson)
                : matches.length === 1 ? matches[0] : undefined
            if (!lesson && !matches.length && classes.length === 1 && subject) {
                const day = new Date(column.date)
                if (!Number.isFinite(day.getTime()) || isoDate(day) !== column.date) return
                const classPk = classes[0].pk
                const key = `${classPk}:${subject.pk}:${column.date}`
                lesson = proposals.get(key)
                if (!lesson) {
                    lesson = { pk: -sourceIndex, fields: {
                        class_pk: classPk, subject_pk: subject.pk, date: day,
                        quarter: quarterFor(day, classPk, allLessons), graphs_pk: [], theme: '',
                    } }
                    proposals.set(key, lesson)
                    missing.push(lesson)
                }
            }
            const topic = column.theme?.trim()
            if (lesson && column.assignment) {
                const { text, names } = column.assignment
                const { pk } = lesson
                const current = options.find(item => item.pk === pk)?.fields.homework || ''
                const repair = repairHomework(current, text)
                if (text || names.length || repair) {
                    tasks.push({ ...column.assignment, lesson: lesson.pk, group: lesson.fields.class_pk,
                        subject: lesson.fields.subject_pk, date: column.date, ...(repair ? { before: current } : {}) })
                }
            }
            if (lesson && topic) propose(topics, lesson.pk, topic)
            const dateOnly = !column.label.replace(/\d+|[\s./·,:–—-]|январ[ья]|феврал[ья]|марта?|апрел[ья]|ма[йя]|июн[ья]|июл[ья]|августа?|сентябр[ья]|октябр[ья]|ноябр[ья]|декабр[ья]/gi, '')
            const label = mappings[id]?.label || graphLabel(column.label)

            if (!lesson || !roster) {
                if (!options.length) warnings.add(`${title}: нет местного занятия на эту дату.`)
                else unresolved.push({ id, title, options, label, lesson: lesson?.pk })
                return
            }

            if (!byLesson.has(lesson.pk)) {
                byLesson.set(lesson.pk, {
                    lesson,
                    columns: new Map(),
                    attendance: new Map(),
                    roster,
                    complete: true,
                })
            }

            const plan = byLesson.get(lesson.pk)!
            if ((column.label || column.rows.length) && (!table.roster?.length || !label)) plan.complete = false
            // Resolve date-only marks after seeing all work types for this lesson.
            const key = label ?? ''
            if (!plan.columns.has(key)) plan.columns.set(key, new Map())
            const scores = plan.columns.get(key)!

            for (const row of column.rows) {
                const pk = plan.roster.match(row.name)
                if (pk === undefined) {
                    warnings.add(`${table.group} · ${row.name}: нет однозначного совпадения.`)
                    continue
                }
                plan.roster.present.add(pk)
                const mark = attendance(row.attendance)
                if (mark && !row.marks.length) propose(plan.attendance, pk, mark)
                if (!label && !dateOnly) continue
                if (row.marks.length === 1 && /^[1-5]$/.test(row.marks[0])) {
                    propose(scores, pk, row.marks[0])
                } else if (row.marks.length) {
                    warnings.add(`${title} · ${row.name}: проверьте ${row.marks.join(', ')} вручную.`)
                }
            }
        })
    })

    for (const { pk, fields } of [...allLessons, ...missing]) {
        const values = topics.get(pk)
        if (values?.size !== 1) continue
        const [theme] = Array.from(values)
        if (theme.length > 128 || theme === fields.theme) continue
        if (pk < 0) fields.theme = theme
        else themes.push({ lesson: pk, group: fields.class_pk, subject: fields.subject_pk,
            date: isoDate(fields.date), before: fields.theme ?? '', theme })
    }

    for (const { lesson, columns, attendance: absences, roster, complete } of Array.from(byLesson.values())) {
        const { graphs_pk, class_pk, subject_pk, date } = lesson.fields
        const inherited = new Map<Pk, string>()
        const existingLabel = (pk: Pk) => allGraphs[pk].label === 'ИКР' ? 'ИК/Р' : allGraphs[pk].label
        const generic = columns.get('')
        columns.delete('')
        // Only explicit work types in a fully matched grid can establish absence.
        const sourceLabels = new Set(columns.keys())
        const types = new Set([...Array.from(columns.keys()), ...graphs_pk.map(existingLabel)])
        if (!types.size) columns.set('ОТВ', generic ?? new Map())
        else if (generic?.size && types.size === 1) {
            const target = Array.from(types)[0]
            if (!columns.has(target)) columns.set(target, new Map())
            generic.forEach((marks, student) => marks.forEach(mark => propose(columns.get(target)!, student, mark)))
        }
        if (types.has('ИК/Р') && !columns.get('ОТВ')?.size) columns.delete('ОТВ')
        for (const scores of Array.from(columns.values())) {
            scores.forEach((_, pk) => absences.delete(pk))
        }
        const canMarkMissing = roster.complete && !roster.ambiguous && roster.present.size > 0

        for (const pk of graphs_pk) {
            const { scores, note, files_pk, has_criteria } = allGraphs[pk]
            const label = existingLabel(pk)
            const extra = complete && canMarkMissing && sourceLabels.size > 0 &&
                !sourceLabels.has(graphLabel(label) ?? label)
            if (extra) {
                if (!roster.students.some(row => scores[row.pk] && frozen(row.fields, class_pk, date)) &&
                    owners.get(pk) === 1 && !note && !files_pk.length && !has_criteria && !allGraphs[pk].analysis_protected &&
                    Object.values(scores).every(cell => !cell.note && /^[НПБДО-]?$/i.test(cell.score))) {
                    removals.push({ lesson: lesson.pk, group: class_pk, subject: subject_pk, date: isoDate(date),
                        label, graph: pk, before: Object.fromEntries(Object.entries(scores).map(([id, cell]) =>
                            [id, cell.score])) })
                }
                continue
            }
            if ((absences.size || canMarkMissing) && !columns.has(label)) columns.set(label, new Map())
            for (const [id, cell] of Object.entries(scores)) {
                const value = cell.score.toUpperCase()
                if (/^[НПД-]$/.test(value)
                    && applicable(label, value)
                    && (label !== 'Д/Р' || !inherited.has(+id))) {
                    inherited.set(+id, value)
                }
            }
        }

        for (const [label, values] of Array.from(columns)) {
            const existing = graphs_pk.filter(pk => existingLabel(pk) === label)
            if (existing.length > 1) {
                warnings.add(`${isoDate(date)} · ${label}: несколько одинаковых граф.`)
                continue
            }

            const graph = existing[0] ?? null
            const cells: Change['cells'] = []

            for (const student of roster.students) {
                if (frozen(student.fields, class_pk, date)) continue
                const pk = student.pk
                const before = graph ? allGraphs[graph].scores[pk]?.score ?? '' : ''
                const proposed = new Set(values.get(pk))
                if (canMarkMissing && !roster.present.has(pk) && !before) proposed.add('-')
                absences.get(pk)?.forEach(mark => {
                    if (applicable(label, mark)) proposed.add(mark)
                })
                const previousMark = inherited.get(pk)
                if (!graph && !proposed.size && previousMark && applicable(label, previousMark)) {
                    proposed.add(previousMark)
                }
                if (proposed.size > 1) {
                    warnings.add(`${student.fields.lastname} ${student.fields.firstname} · ${label}: противоречивые значения.`)
                    continue
                }
                const value = Array.from(proposed)[0]
                if (value && value !== before.toUpperCase()) {
                    cells.push({ student: pk, before, value })
                }
            }

            if (!graph || cells.length) {
                changes.push({
                    lesson: lesson.pk,
                    group: class_pk,
                    subject: subject_pk,
                    date: isoDate(date),
                    graph,
                    label,
                    cells,
                })
            }
        }
    }

    return { changes, warnings: Array.from(warnings), unresolved, missing, themes, removals, tasks }
}
