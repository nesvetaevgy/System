import { isCancelledLesson } from '../../participation'
import { Graphs, Lesson } from '../../types'

export interface LessonChecklist {
    start: string[]
    main: string[]
    summary: string[]
    end: string[]
}

export const LESSON_HINTS: Record<string, string> = {
    'Становимся по рассадке': 'В файле на моем рабочем столе или распечатано на доске',
    'Отмечаем присутствие': 'Если не отмечены с утра',
    'Меняемся тетрадями': 'Сначала собирают двое, потом раздают двое',
    'Напомнить о тетрадях': '4 клетки отступа от предыдущей работы, красную строку не занимаем, пишем всё и аккуратно',
    'Получаем к/р': 'Двое раздают тетради, я раздаю варианты',
    'Момент информации': 'Дальше после вопросов, каждой задачи и после занятия',
    'Сдаем тетради': 'Сами кладите на стол',
    'Подводим итоги': 'Что сегодня узнали?',
    'Проверка парт': 'Чтобы выявить загрязнение',
}

function active(items: (string | false)[]): string[] {
    return items.filter((item): item is string => Boolean(item))
}

export function canonicalLabel(label: string) {
    if (label === 'ПР') return 'П Р'
    if (label === 'C/Р') return 'С/Р'
    if (label === 'ИКР') return 'ИК/Р'
    if (label === 'ВК/Р') return 'ВКР'
    return label
}

export function lessonChecklist(lesson: Lesson, hasControlWork: boolean): LessonChecklist {
    const subjectPk = lesson.fields.subject_pk
    return {
        start: active([
            lesson.fields.first_lesson && 'Опускаем все стулья',
            'Становимся по рассадке',
            'Достаем нужное',
            'Садимся',
            lesson.fields.change_notebooks && 'Меняемся тетрадями',
            'Отмечаем присутствие',
            'Проверяем д/з',
        ]),
        main: active([
            ...(hasControlWork
                ? ['Получаем к/р']
                : [
                    `Записываем ${subjectPk === 4 ? 'дату, работу' : 'дату'} и тему`,
                    'Напомнить о тетрадях',
                ]),
            'Момент информации',
            'Проводим занятие',
        ]),
        summary: active([
            hasControlWork && 'Сдаем к/р',
            lesson.fields.pick_notebooks && 'Сдаем тетради',
            'Подводим итоги',
            'Задаём домашнее задание',
        ]),
        end: active([
            'Проверка парт',
            lesson.fields.last_lesson && 'Поднимаем все стулья',
            'Прощаемся',
            'Пишем докладные при необходимости',
            'Выставляем оценки',
        ]),
    }
}

// Keep persisted checklist keys independent of the wording on the map.
export function stepTitle(key: string) {
    switch (key) {
        case 'Получаем предыдущее д/з': return 'Получаем д/з'
        // Older journals stored the assignment step under this name.
        case 'Получаем д/з':
        case 'Задаём домашнее задание':
        case 'Задаем д/з':
        case 'Задаём д/з': return 'Задаем д/з'
        case 'Проверка парт': return 'Проверяем парты'
        case 'Пишем докладные при необходимости': return 'Пишем докладные'
        case 'Выставляем оценки': return 'Проверяем сданные работы'
        default: return key
    }
}

export function checklistHints(lesson: Lesson, control: boolean): Record<string, string> {
    return {
        ...LESSON_HINTS,
        'Достаем нужное': control ? 'Только ручки, все остальное убираем, а портфели закрываем' :
            `${lesson.fields.subject_pk === 4 ? 'Учебники, тетради' : 'Тетради'} и пеналы, телефоны убираем`,
    }
}

export function routeSteps(lesson: Lesson, graphs: Graphs) {
    const control = lesson.fields.graphs_pk.some(pk => graphs[pk]?.label === 'К/Р')
    const list = lessonChecklist(lesson, control)
    const checked = new Set((lesson.fields.puncts ?? []).filter(p => p.checked).map(p => stepTitle(p.title)))
    return [...list.start, ...list.main, ...list.summary, ...list.end]
        .map(title => ({ title, checked: checked.has(stepTitle(title)) }))
}

export function halted(lesson: Lesson) {
    return isCancelledLesson(lesson) || lesson.fields.events?.some(e =>
        ['cancel', 'missed', 'taken', 'interrupt'].includes(e.kind))
}

export function unfinished(lesson: Lesson, graphs: Graphs, now = new Date()) {
    const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())
    return lesson.fields.date.getTime() <= today && !halted(lesson) &&
        routeSteps(lesson, graphs).some(step => !step.checked)
}
