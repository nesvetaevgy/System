export interface Answer<Result> {
    ok: boolean
    result: Result
}

export type Pk = number
export interface Subject {
    pk: Pk
    fields: {
        title: string
        classes_pk: Pk[]
    }
}
export interface Class {
    pk: Pk,
    fields: {
        title: string
    }
}
export interface Student {
    pk: Pk
    fields: {
        subjects_pk: Pk[]
        enrollments?: [Pk, Pk][]
        freezes?: [Pk, string, string | null][]
        class_pk: Pk
        lastname: string
        firstname: string
        patronymic?: string
    }
}
export interface LessonPenalty {
    in_memo?: boolean
    pk: Pk
    student_id: Pk
    note: string
    cancelled: boolean
}
export interface LessonEvent {
    pk: number
    kind: string
    step: string
    student_id: number | null
    penalty_id: number | null
    note: string
}
export interface Lesson {
    pk: Pk
    fields: {
        subject_pk: Pk
        class_pk: Pk
        quarter: number
        graphs_pk: Pk[]
        date: Date
        theme: string
        transfer_reason: string | null
        theme_fact: string
        themes_repeat: string
        description: string
        files_pk: Pk[]
        tasks: Task[]
        events?: LessonEvent[]
        penalties?: LessonPenalty[]
        homework: string
        homework_files_pk?: Pk[]
        pick_notebooks: boolean
        change_notebooks: boolean
        first_lesson: boolean
        last_lesson: boolean
        puncts: Punct[]
    }
}
export type Graphs = Record<Pk, Graph['fields']>
export interface Graph {
    pk: Pk
    fields: {
        label: string
        weight?: number
        has_criteria?: boolean
        analysis_protected?: boolean
        scores: Record<Pk, Cell>
        files_pk: Pk[]
        note: string
    }
}
export interface Cell {
    score: string
    note: string
}
export interface Score {
    pk: Pk
    fields: Cell & { student_pk: Pk }
}
export type Files = Record<Pk, File['fields']>
export interface File {
    pk: Pk
    fields: {
        file: string
    }
}
export interface Punct {
    title: string
    checked: boolean
}
export interface Task {
    optional?: boolean
    fileId?: Pk
    independent?: Pk[]
    uuid: string
    text: string
    answer: string
    yokes: Record<string, string>
    student_fullname: string
    recipient_ids?: Record<string, Pk>
}

export interface DialogBigConf {
    type: string
    classPk?: Pk
    studentPk?: Pk
    lessonPk?: Pk
    graphPk?: Pk
}
