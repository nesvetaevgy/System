import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import axios from 'axios'
import App from './App'
import { InputDate } from './components/dialog/InputDate'
import { JournalProvider } from './useJournal'

jest.mock('axios', () => ({ get: jest.fn(), post: jest.fn() }))

const column = { label: 'Р/У', scores: {}, files_pk: [], note: '' }
const journal = {
    allSubjects: [{ pk: 3, fields: { title: 'Предмет', classes_pk: [2] } }],
    allClasses: [{ pk: 2, fields: { title: '7А' } }],
    allStudents: [{ pk: 1, fields: {
        lastname: 'Ученик', firstname: 'Тест', subjects_pk: [3], class_pk: 2, his_egely: true
    } }],
    allLessons: [{ pk: 10, fields: {
        subject_pk: 3, class_pk: 2, quarter: 1, date: '2026-09-10', graphs_pk: [8],
        files_pk: [], tasks: [], puncts: [], theme: '', theme_fact: '', description: '', homework: ''
    } }],
    allGraphs: { 8: column },
    allFiles: {}
}

test('freeze keeps history visible, blocks input and changes only the selected class', async () => {
    const data = { ...journal, allGraphs: { 8: { ...column, scores: { 1: { score: '4', note: '' } } } } }
    jest.mocked(axios.get).mockResolvedValueOnce({ data: { result: data } })
    const frozen = { ...journal.allStudents[0].fields, freezes: [[2, '2026-09-10', null]] }
    jest.mocked(axios.post).mockResolvedValueOnce({ data: { result: { pk: 1, catalog: {
        ...journal, allStudents: [{ pk: 1, fields: frozen }],
    } } } }).mockResolvedValueOnce({ data: { result: { pk: 1, catalog: journal } } })
    render(<JournalProvider><App /></JournalProvider>)
    const field = await screen.findByDisplayValue('4') as HTMLInputElement
    fireEvent.contextMenu(field)
    fireEvent.click(await screen.findByText('Заморозить'))
    await waitFor(() => expect(field.readOnly).toBe(true))
    expect(screen.getByText('Всего: 1, активных: 0')).toBeTruthy()
    expect(field.value).toBe('4')
    expect(screen.getByText('4,00')).toBeTruthy()
    expect(axios.post).toHaveBeenCalledWith('/interface/change_catalog', {
        action: 'freeze', pk: 1, group: 2, subject: 3,
    })
    fireEvent.contextMenu(field)
    fireEvent.click(await screen.findByText('Разморозить'))
    await waitFor(() => expect(field.readOnly).toBe(false))
    expect(screen.getByText('Всего: 1, активных: 1')).toBeTruthy()
    expect(field.value).toBe('4')
})

test('returning from admin refreshes subject-specific classes', async () => {
    jest.mocked(axios.get).mockResolvedValueOnce({ data: { result: journal } })
    render(<JournalProvider><App /></JournalProvider>)
    await screen.findByText('7А')
    jest.mocked(axios.get).mockResolvedValueOnce({ data: { result: {
        allStudents: [], allClasses: [...journal.allClasses, { pk: 7, fields: { title: '8Б' } }],
        allSubjects: [...journal.allSubjects, { pk: 4, fields: { title: 'Новый', classes_pk: [7] } }],
    } } })
    fireEvent.focus(window)
    fireEvent.click(await screen.findByText('Новый'))
    expect(await screen.findByText('8Б')).toBeTruthy()
    expect(screen.queryByText('7А')).toBeNull()
})

test('memo includes only checked remarks and drops cancelled entries', async () => {
    const second = { pk: 2, fields: { ...journal.allStudents[0].fields, lastname: 'Другой' } }
    jest.mocked(axios.get).mockResolvedValueOnce({ data: { result: {
        ...journal, allStudents: [...journal.allStudents, second],
    } } }).mockResolvedValue({ data: { result: {
        school: 'Школа', director: 'Директор', teacher: 'Учитель', signature: 'Подпись',
    } } })
    jest.mocked(axios.post).mockImplementation(async (_, payload) => {
        const data = payload as { student_pk: number, value?: string, action: string }
        return { data: { result: { pk: data.student_pk, student_id: data.student_pk,
            note: data.action === 'note' ? data.value : '', in_memo: data.action === 'memo' && !!data.value, cancelled: data.action === 'cancel' } } }
    })
    render(<JournalProvider><App /></JournalProvider>)
    fireEvent.click(await screen.findByText('10.09'))
    for (const id of [1, 2]) {
        fireEvent.change(await screen.findByLabelText('Ученик №' + id), { target: { value: id } })
        const note = await screen.findByLabelText('Причина №' + id)
        fireEvent.change(note, { target: { value: 'Случай ' + id } })
        fireEvent.blur(note)
    }
    const choices = screen.getAllByLabelText('Включить в докладную') as HTMLInputElement[]
    expect(choices.every(choice => !choice.checked)).toBe(true)
    expect((screen.getByText('Написать докладную') as HTMLButtonElement).disabled).toBe(true)
    for (const choice of choices) {
        fireEvent.click(choice)
        await waitFor(() => expect(choice.checked).toBe(true))
    }
    fireEvent.click(screen.getByText('Написать докладную'))
    const memo = within(await screen.findByLabelText('Черновик докладной'))
    expect(memo.getByText(/неподобающем поведении учеников 7А класса/)).toBeTruthy()
    expect(memo.getAllByRole('textbox')).toHaveLength(2)
    expect(memo.getByDisplayValue('Случай 1')).toBe(memo.getByLabelText('Причина — Ученик Тест'))
    const secondReason = memo.getByLabelText('Причина — Другой Тест')
    expect(memo.getByDisplayValue('Случай 2')).toBe(secondReason)
    fireEvent.change(secondReason, { target: { value: 'Уточнение' } })
    expect(memo.getByDisplayValue('Уточнение')).toBeTruthy()
    fireEvent.click(within(screen.getByLabelText('Черновик докладной')).getByText('Закрыть'))
    fireEvent.click(screen.getByLabelText('Удалить строку №2'))
    await waitFor(() => expect(screen.queryByLabelText('Причина №2')).toBeNull())
    fireEvent.click(screen.getByText('Написать докладную'))
    expect(within(await screen.findByLabelText('Черновик докладной')).getAllByRole('textbox')).toHaveLength(1)
})

const originalFetch = window.fetch
const originalCrypto = window.crypto

afterEach(() => {
    window.fetch = originalFetch
    Object.defineProperty(window, 'crypto', { configurable: true, value: originalCrypto })
})

function prepareSync(missing = false) {
    Object.defineProperty(window, 'crypto', {
        configurable: true, value: { randomUUID: () => '11111111-2222-4333-8444-555555555555' }
    })
    const report = { status: 'ready', warnings: [], tables: [{
        group: '7А', subject: 'Предмет', lessons: [
            { date: '2026-09-10', label: 'Р/У', theme: missing ? 'Сложение' : undefined,
                rows: [{ name: 'Ученик Тест', marks: ['4'], attendance: '' }] },
            { date: missing ? '2026-09-11' : '2026-11-10', label: '11.09', theme: 'Дроби',
                rows: [{ name: 'Ученик Тест', marks: ['3'], attendance: '' }] },
            { date: '2026-09-10', label: 'Ответ', rows: [{ name: 'Ученик Тест', marks: ['5'], attendance: '' }] }
        ]
    }] }
    const api = jest.fn(async (_url: string, options: RequestInit) => {
        const { action, lessons } = JSON.parse(String(options.body))
        const result: unknown = action === 'sync' ? report : lessons ? {
            lessons: [{ pk: 11, fields: { ...journal.allLessons[0].fields, date: '2026-09-11',
                theme: lessons[0].theme, graphs_pk: [] } }],
            changes: [{ graph: 12, lesson: 11, label: 'ОТВ', scores: { 1: { score: '3', note: '' } } }],
        } : [
            { graph: 8, lesson: 10, label: 'Р/У', scores: { 1: { score: '4', note: '' } } },
            { graph: 9, lesson: 10, label: 'ОТВ', scores: { 1: { score: '5', note: '' } } }
        ]
        return { ok: true, headers: { get: () => 'application/json' }, json: async () => ({ ok: true, result }) }
    })
    window.fetch = api as unknown as typeof fetch
    return api
}

test('выбранное занятие и его оценки появляются вместе только после подтверждения', async () => {
    const api = prepareSync(true)
    const lesson = journal.allLessons[0]
    jest.mocked(axios.get).mockResolvedValueOnce({ data: { result: {
        ...journal, allLessons: [{ ...lesson, fields: { ...lesson.fields, theme: 'Прежняя' } }],
    } } })
    render(<JournalProvider><App /></JournalProvider>)
    fireEvent.click(await screen.findByRole('button', { name: /Загрузить изменения/ }))
    const date = await screen.findByRole('checkbox', { name: '11.09 · Дроби' })
    expect(screen.getByText('Прежняя').tagName).toBe('DEL')
    expect(screen.queryByLabelText('Дневник.ру: 3')).toBeNull()
    fireEvent.click(date)
    expect(screen.getByLabelText('Дневник.ру: 3')).toBeTruthy()
    fireEvent.click(date)
    expect(screen.queryByLabelText('Дневник.ру: 3')).toBeNull()
    expect(api).toHaveBeenCalledTimes(1)
    const topic = screen.getByRole('checkbox', { name: /Сложение/ })
    fireEvent.click(topic)
    fireEvent.click(screen.getByText('Отметить все изменения'))
    expect((topic as HTMLInputElement).checked).toBe(true)
    expect((date as HTMLInputElement).checked).toBe(true)
    expect(api).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByText('Подтвердить'))
    expect(await screen.findByDisplayValue('3')).toBeTruthy()
    const body = JSON.parse(String(api.mock.calls[1][1].body))
    expect(body.themes).toEqual([{ lesson: 10, date: '2026-09-10', group: 2, subject: 3,
        before: 'Прежняя', theme: 'Сложение' }])
    expect(body.lessons).toEqual([{ lesson: -2, date: '2026-09-11', group: 2, subject: 3, quarter: 1, theme: 'Дроби' }])
    expect(body.changes.find((item: { lesson: number }) => item.lesson === -2).cells[0].value).toBe('3')
    expect(screen.queryByText('Добавить занятия')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '10.09' }))
    expect((screen.getByPlaceholderText('Тема по программе') as HTMLTextAreaElement).value).toBe('Сложение')
    fireEvent.click(screen.getByRole('button', { name: 'Закрыть' }))
    fireEvent.click(screen.getByRole('button', { name: '11.09' }))
    expect((screen.getByPlaceholderText('Тема по программе') as HTMLTextAreaElement).value).toBe('Дроби')
})

test('лишняя графа остаётся до подтверждения и её можно исключить', async () => {
    const api = prepareSync()
    const lesson = journal.allLessons[0]
    jest.mocked(axios.get).mockResolvedValueOnce({ data: { result: {
        ...journal, allLessons: [{ ...lesson, fields: { ...lesson.fields, graphs_pk: [8, 9] } }],
        allGraphs: { 8: column, 9: { ...column, label: 'ОТВ', scores: { 1: { score: 'Н', note: '' } } } },
    } } })
    const result = { status: 'ready', warnings: [], tables: [{
        group: '7А', subject: 'Предмет', roster: ['Ученик Тест'],
        lessons: [{ date: '2026-09-10', label: 'Р/У', rows: [] }],
    }] }
    for (const response of [result, { lessons: [], changes: [], removed: [9] }]) {
        api.mockResolvedValueOnce({ ok: true, headers: { get: () => 'application/json' },
            json: async () => ({ ok: true, result: response }) })
    }
    render(<JournalProvider><App /></JournalProvider>)
    fireEvent.click(await screen.findByRole('button', { name: /Загрузить изменения/ }))
    const checkbox = await screen.findByRole('checkbox', { name: /10.09 · ОТВ/ })
    fireEvent.click(checkbox)
    expect(screen.queryByText('Подтвердить')).toBeNull()
    fireEvent.click(screen.getByText('Отметить все изменения'))
    expect(screen.getByDisplayValue('Н')).toBeTruthy()
    expect(api).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByText('Подтвердить'))
    await waitFor(() => expect(screen.queryByDisplayValue('Н')).toBeNull())
    expect(JSON.parse(String(api.mock.calls[1][1].body)).removals).toMatchObject([{ graph: 9, before: { 1: 'Н' } }])
})

test('миниатюра Пеппы открывает модель только на время показа окна', async () => {
    const context = jest.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
    try {
        render(<JournalProvider><App /></JournalProvider>)
        const portraitButton = await screen.findByRole('button', { name: 'Пеппа' })
        expect(context).not.toHaveBeenCalled()
        fireEvent.click(portraitButton)
        fireEvent.click(portraitButton)
        fireEvent.keyDown(document.body, { key: 'Escape' })
        fireEvent.click(document.body)
        expect(screen.getByRole('button', { name: 'Танец Пеппы' })).toBeTruthy()
        fireEvent.click(screen.getByRole('button', { name: 'Закрыть Пеппу' }))
        expect(screen.queryByRole('complementary', { name: 'Пеппа' })).toBeNull()
    } finally {
        context.mockRestore()
    }
})

test('форма выхода использует POST с токеном Django', async () => {
    document.cookie = 'csrftoken=logout-token'
    try {
        render(<JournalProvider><App /></JournalProvider>)
        const logout = await screen.findByRole('button', { name: 'Выйти из журнала' }) as HTMLButtonElement
        expect(logout.form?.getAttribute('action')).toBe('/logout/')
        expect(logout.form?.method).toBe('post')
        expect(new FormData(logout.form!).get('csrfmiddlewaretoken')).toBe('logout-token')
    } finally {
        document.cookie = 'csrftoken=; Max-Age=0'
    }
})

test('подсказки не сохраняются при фокусе и отмене', async () => {
    const api = prepareSync()
    render(<JournalProvider><App /></JournalProvider>)
    fireEvent.click(await screen.findByRole('button', { name: /Загрузить изменения/ }))
    const field = await screen.findByLabelText('Дневник.ру: 5') as HTMLInputElement
    expect(field.value).toBe('')
    fireEvent.focus(field)
    fireEvent.blur(field)
    expect(screen.getAllByRole('textbox')).toHaveLength(2)
    fireEvent.click(screen.getByText('Не подтверждать'))
    expect(screen.getAllByRole('textbox')).toHaveLength(1)
    expect(axios.post).not.toHaveBeenCalled()
    expect(api.mock.calls.map(([, options]) => JSON.parse(String(options.body)).action)).toEqual(['sync', 'close'])
})

test('пакетное подтверждение заменяет подсказки сохранёнными ячейками', async () => {
    const api = prepareSync()
    const lesson = journal.allLessons[0]
    jest.mocked(axios.get).mockResolvedValueOnce({ data: { result: {
        ...journal,
        allLessons: [lesson, { pk: 11, fields: {
            ...lesson.fields, quarter: 2, date: '2026-11-10', graphs_pk: [],
        } }],
    } } })
    render(<JournalProvider><App /></JournalProvider>)
    fireEvent.click(await screen.findByRole('button', { name: /Загрузить изменения/ }))
    fireEvent.click(await screen.findByText('Подтвердить'))
    expect(await screen.findByDisplayValue('5')).toBeTruthy()
    expect(screen.getByDisplayValue('4')).toBeTruthy()
    expect(screen.queryByText('Подтвердить')).toBeNull()
    const data = JSON.parse(String(api.mock.calls[1][1].body))
    expect(data.action).toBe('apply')
    expect(data.changes.map((change: { lesson: number }) => change.lesson)).toEqual([10, 10])
    expect(data.changes[1].graph).toBeNull()
})

test('ввод в подсказку создаёт графу, сохраняет именно введённую оценку и оставляет другие подсказки', async () => {
    const api = prepareSync()
    jest.mocked(axios.post).mockResolvedValueOnce({ data: { result: {
        pk: 9, fields: { ...column, label: 'ОТВ' }
    } } }).mockResolvedValueOnce({ data: { result: [
        { graph_pk: 9, score: { pk: 1, fields: { student_pk: 1, score: '3', note: '' } } }
    ] } })
    render(<JournalProvider><App /></JournalProvider>)
    fireEvent.click(await screen.findByRole('button', { name: /Загрузить изменения/ }))
    const field = await screen.findByLabelText('Дневник.ру: 5')
    fireEvent.change(field, { target: { value: '3' } })
    fireEvent.blur(field)
    await waitFor(() => expect(screen.queryByLabelText('Дневник.ру: 5')).toBeNull())
    expect(screen.getByDisplayValue('3')).toBeTruthy()
    expect(screen.getByLabelText('Дневник.ру: 4')).toBeTruthy()
    expect(api).toHaveBeenCalledTimes(1)
    expect(axios.post).toHaveBeenCalledTimes(2)
})

beforeEach(() => {
    HTMLDialogElement.prototype.showModal = function () { this.open = true }
    HTMLDialogElement.prototype.close = function () { this.open = false }
    jest.clearAllMocks()
    localStorage.clear()
    jest.mocked(axios.get).mockResolvedValue({ data: { result: journal } })
})

test('пустой журнал оценок доступен, у ученика нет значков, отметка приходит с новой графой', async () => {
    render(<JournalProvider><App /></JournalProvider>)
    const field = await screen.findByRole('textbox') as HTMLInputElement
    expect(screen.getByText('Ученик Тест')).toBeTruthy()
    expect(screen.queryByRole('img')).toBeNull()
    const cell = { score: 'Н', note: '' }
    let finish!: () => void
    jest.mocked(axios.post).mockImplementationOnce(() => new Promise(resolve => {
        finish = () => resolve({ data: { result: [
            { graph_pk: 8, score: { pk: 1, fields: { ...cell, student_pk: 1 } } }
        ] } })
    })).mockResolvedValueOnce({ data: { result: {
        pk: 9, fields: { ...column, label: 'ОТВ', scores: { 1: cell } }
    } } }).mockResolvedValueOnce({ data: { result: {
        pk: 11, fields: { ...column, label: 'Д/Р', scores: {} }
    } } })
    fireEvent.change(field, { target: { value: 'Н' } })
    fireEvent.blur(field)
    fireEvent.click(screen.getByRole('button', { name: '10.09' }))
    fireEvent.click(screen.getByText('ОТВ', { selector: '.button' }))
    fireEvent.click(screen.getByText('Д/Р', { selector: '.button' }))
    await waitFor(() => expect(axios.post).toHaveBeenCalledTimes(1))
    expect(axios.post).toHaveBeenCalledWith('/interface/update_score_score', {
        lesson_pk: 10, graph_pk: 8, student_pk: 1, value: 'Н'
    })
    finish()
    await waitFor(() => expect(screen.getAllByDisplayValue('Н')).toHaveLength(2))
    expect(axios.post).toHaveBeenNthCalledWith(2, '/interface/create_lesson_graph', {
        lesson_pk: 10, graph_label: 'ОТВ'
    })
    expect(await screen.findByText('Д/Р', { selector: '.table-graph_label' })).toBeTruthy()
    expect(axios.post).toHaveBeenCalledTimes(3)
    expect(screen.getAllByDisplayValue('Н')).toHaveLength(2)
    expect(axios.get).toHaveBeenCalledTimes(1)
})

test('ответ сервера обновляет и ранее редактированную ячейку, и соседнюю графу', async () => {
    jest.mocked(axios.get).mockResolvedValueOnce({ data: { result: {
        ...journal,
        allLessons: [{ pk: 10, fields: { ...journal.allLessons[0].fields, graphs_pk: [8, 9] } }],
        allGraphs: { 8: column, 9: { ...column, label: 'К/Р' } }
    } } })
    render(<JournalProvider><App /></JournalProvider>)
    const [first, second] = await screen.findAllByRole('textbox')
    const change = (graph_pk: number, score: string) => ({
        graph_pk, score: { pk: graph_pk, fields: { score, note: '', student_pk: 1 } }
    })
    jest.mocked(axios.post).mockResolvedValueOnce({ data: { result: [change(8, '4')] } })
        .mockResolvedValueOnce({ data: { result: [change(8, 'Д'), change(9, 'Д')] } })
    fireEvent.change(first, { target: { value: '4' } })
    fireEvent.blur(first)
    await waitFor(() => expect(first.classList.contains('green')).toBe(true))
    fireEvent.change(second, { target: { value: 'Д' } })
    fireEvent.blur(second)
    await waitFor(() => expect(screen.getAllByDisplayValue('Д')).toHaveLength(2))
})

test('отмена ввода, сохранение по Enter и цвет среднего', async () => {
    jest.mocked(axios.post).mockResolvedValueOnce({ data: { result: [
        { graph_pk: 8, score: { pk: 2, fields: { student_pk: 1, score: '5', note: '' } } }
    ] } })
    render(<JournalProvider><App /></JournalProvider>)
    const field = await screen.findByRole('textbox') as HTMLInputElement
    field.focus()
    fireEvent.change(field, { target: { value: '2' } })
    fireEvent.keyDown(field, { key: 'Escape' })
    expect(field.value).toBe('')
    expect(axios.post).not.toHaveBeenCalled()
    field.focus()
    fireEvent.change(field, { target: { value: '5' } })
    fireEvent.keyDown(field, { key: 'Enter' })
    await waitFor(() => expect(field.classList.contains('blue')).toBe(true))
    expect(axios.post).toHaveBeenCalledTimes(1)
    expect(screen.getByText('5,00').classList.contains('blue')).toBe(true)
})

test('таблица без повторной шапки и заметок, прежние задания доступны', async () => {
    const lesson = journal.allLessons[0]
    jest.mocked(axios.get).mockResolvedValueOnce({ data: { result: {
        ...journal,
        allLessons: [{ ...lesson, fields: { ...lesson.fields, tasks: [{ text: 'Пример задания' }] } }],
        allGraphs: { 8: { ...column, note: 'Текст графы', scores: { 1: { score: '3', note: 'Текст оценки' } } } },
    } } })
    render(<JournalProvider><App /></JournalProvider>)
    const field = await screen.findByDisplayValue('3')
    expect(screen.queryByRole('heading')).toBeNull()
    expect(screen.queryByText(/Занятий|Ученики|Заметки/)).toBeNull()
    fireEvent.keyDown(document, { key: 'Alt', ctrlKey: true, altKey: true })
    expect(screen.queryByRole('complementary')).toBeNull()
    fireEvent.contextMenu(field)
    expect(screen.queryByLabelText('Вес оценки')).toBeNull()
    expect(screen.queryByLabelText('Вес графы')).toBeNull()
    expect(screen.queryByPlaceholderText(/Заметка/)).toBeNull()
    jest.mocked(axios.post).mockResolvedValueOnce({ data: { result: { included: false, topics: [], selected: [] } } })
    fireEvent.click(screen.getByText('Р/У'))
    await screen.findByRole('checkbox', { name: 'Учитывать в анализе контрольных работ' })
    expect(axios.post).toHaveBeenCalledTimes(1)
    expect(axios.post).toHaveBeenCalledWith('/interface/graph_analysis', { lesson_pk: 10, graph_pk: 8 })
    jest.mocked(axios.post).mockClear()
    expect(screen.queryByText('Название графы')).toBeNull()
    expect(screen.getByRole('textbox', { name: 'Название графы' })).toBe(screen.getByDisplayValue('Р/У'))
    expect(screen.queryByDisplayValue('Текст графы')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '10.09' }))
    expect(screen.getByDisplayValue('Пример задания')).toBeTruthy()
    expect(screen.getByPlaceholderText('Возможный ответ')).toBeTruthy()
    expect(screen.getByLabelText('Дата занятия')).toBeTruthy()
    const title = screen.getByRole('textbox', { name: 'Фактическая тема' })
    expect(title.getAttribute('rows')).toBe('2')
    fireEvent.pointerDown(title)
    fireEvent.focus(title)
    expect(title.hasAttribute('data-pointer-focus')).toBe(true)
    fireEvent.blur(title)
    fireEvent.focus(title)
    expect(title.hasAttribute('data-pointer-focus')).toBe(false)
    for (const name of ['Тема по программе', 'Описание занятия', 'Домашнее задание']) {
        const field = screen.getByRole('textbox', { name }) as HTMLTextAreaElement
        expect(field.placeholder).toBe(name)
        expect(field.value).toBe('')
        expect(screen.queryByText(name)).toBeNull()
    }
    expect(screen.getByRole('checkbox', { name: 'Меняемся тетрадями', checked: false })).toBeTruthy()
    expect(screen.getByLabelText('Прикрепить файл')).toBeTruthy()
    const description = screen.getByLabelText('Описание занятия')
    const attach = screen.getByLabelText('Прикрепить файл')
    const homework = screen.getByLabelText('Домашнее задание')
    expect(description.compareDocumentPosition(attach) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(attach.compareDocumentPosition(homework) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    const homeworkFiles = screen.getByLabelText('Прикрепить файл домашнего задания')
    expect(homework.compareDocumentPosition(homeworkFiles) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(axios.post).not.toHaveBeenCalled()
})

test('пустая четверть позволяет добавить первое занятие', async () => {
    render(<JournalProvider><App /></JournalProvider>)
    fireEvent.click(await screen.findByRole('button', { name: '2 четверть' }))
    expect(screen.getByText(/пока нет занятий/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Добавить занятие' })).toBeTruthy()
    expect(axios.get).toHaveBeenCalledTimes(1)
})

test('заполненная графа удаляется только после подтверждения', async () => {
    jest.mocked(axios.get).mockResolvedValueOnce({ data: { result: {
        ...journal, allGraphs: { 8: { ...column, scores: { 1: { score: '4', note: '' } } } }
    } } })
    jest.mocked(axios.post).mockResolvedValueOnce({ data: { result: 8 } })
    render(<JournalProvider><App /></JournalProvider>)
    fireEvent.click(await screen.findByText('10.09'))
    const graph = screen.getByText('Р/У', { selector: '.button' })
    fireEvent.click(graph)
    const cancel = screen.getByText('Отмена')
    expect(cancel.matches(':focus')).toBe(true)
    fireEvent.click(cancel)
    await waitFor(() => expect(screen.queryByText('Отмена')).toBeNull())
    expect(axios.post).not.toHaveBeenCalled()
    expect(screen.getByDisplayValue('4')).toBeTruthy()
    fireEvent.click(graph)
    fireEvent.click(await screen.findByText('Удалить'))
    await waitFor(() => expect(axios.post).toHaveBeenCalledWith('/interface/delete_lesson_graph',
        { lesson_pk: 10, graph_label: 'Р/У' }))
    expect(axios.post).toHaveBeenCalledTimes(1)
})

test('причина переноса сохраняется отдельно и видна при повторном открытии занятия', async () => {
    jest.mocked(axios.post).mockResolvedValueOnce({ data: { result: null } })
    render(<JournalProvider><App /></JournalProvider>)
    fireEvent.click(await screen.findByText('10.09'))
    const reason = screen.getByLabelText('Причина переноса')
    fireEvent.blur(reason)
    expect(axios.post).not.toHaveBeenCalled()
    fireEvent.change(reason, { target: { value: 'Изменение расписания' } })
    fireEvent.blur(reason)
    await waitFor(() => expect(axios.post).toHaveBeenCalledWith('/interface/update_lesson_transfer_reason',
        { lesson_pk: 10, value: 'Изменение расписания' }))
    fireEvent.click(screen.getByLabelText('Закрыть'))
    fireEvent.click(screen.getByText('10.09'))
    expect(screen.getByDisplayValue('Изменение расписания')).toBeTruthy()
    expect(axios.post).toHaveBeenCalledTimes(1)
})

test('календарь выгрузки ограничивает выбор диапазоном включительно при смене месяца', () => {
    const change = jest.fn()
    render(<InputDate label="С" defaultValue="2026-09-10" min="2026-09-10" max="2026-10-04" onChange={change} />)
    fireEvent.click(screen.getByLabelText('С'))
    expect(screen.getByLabelText('09.09.2026')).toHaveProperty('disabled', true)
    expect(screen.getByLabelText('10.09.2026')).toHaveProperty('disabled', false)
    fireEvent.click(screen.getByLabelText('Следующий месяц'))
    expect(screen.getByLabelText('05.10.2026')).toHaveProperty('disabled', true)
    expect(change).not.toHaveBeenCalled()
    fireEvent.click(screen.getByLabelText('04.10.2026'))
    expect(change).toHaveBeenCalledWith('2026-10-04')
})

test('календарь не меняет занятие до выбора даты и сохраняет високосный день', async () => {
    jest.mocked(axios.post).mockResolvedValueOnce({ data: { result: null } })
    render(<JournalProvider><App /></JournalProvider>)
    fireEvent.click(await screen.findByText('10.09'))
    const date = screen.getByLabelText('Дата занятия')
    fireEvent.click(date)
    fireEvent.click(screen.getByLabelText('Следующий месяц'))
    fireEvent.click(screen.getByText('Отмена'))
    expect(axios.post).not.toHaveBeenCalled()
    fireEvent.click(date)
    fireEvent.change(screen.getByLabelText('Год'), { target: { value: '2028' } })
    fireEvent.change(screen.getByLabelText('Месяц'), { target: { value: '1' } })
    fireEvent.click(screen.getByLabelText('29.02.2028'))
    await waitFor(() => expect(axios.post).toHaveBeenCalledWith('/interface/update_lesson_date',
        { lesson_pk: 10, value: '2028-02-29' }))
    expect(axios.post).toHaveBeenCalledTimes(1)
})

test('вес вида работы из журнала пересчитывает среднее без ручного выставления веса', async () => {
    jest.mocked(axios.get).mockResolvedValueOnce({ data: { result: {
        ...journal,
        allLessons: [{ pk: 10, fields: { ...journal.allLessons[0].fields, graphs_pk: [8, 9] } }],
        allGraphs: {
            8: { ...column, weight: 2, scores: { 1: { score: '5', note: '' } } },
            9: { ...column, label: 'ОТВ', weight: 1, scores: { 1: { score: '3', note: '' } } },
        }
    } } })
    render(<JournalProvider><App /></JournalProvider>)
    expect((await screen.findByText('4,33')).classList.contains('green')).toBe(true)
    fireEvent.contextMenu(screen.getByDisplayValue('5'))
    expect(screen.queryByLabelText('Вес оценки')).toBeNull()
    jest.mocked(axios.post).mockResolvedValueOnce({ data: { result: { included: false, topics: [], selected: [] } } })
    fireEvent.click(screen.getByText('Р/У'))
    await screen.findByRole('checkbox', { name: 'Учитывать в анализе контрольных работ' })
    expect(axios.post).toHaveBeenCalledTimes(1)
    expect(axios.post).toHaveBeenCalledWith('/interface/graph_analysis', { lesson_pk: 10, graph_pk: 8 })
    jest.mocked(axios.post).mockClear()
    expect(screen.queryByLabelText('Вес графы')).toBeNull()
    expect(axios.post).not.toHaveBeenCalled()
})

test('старшие классы показывают средние баллы двух семестров отдельно по учебным годам', async () => {
    const lessons = [
        [1, '2026-09-10'], [2, '2026-11-10'], [3, '2027-02-10'], [4, '2027-04-10'], [1, '2025-09-10'],
    ].map(([quarter, date], index) => ({
        pk: index + 1, fields: { ...journal.allLessons[0].fields, quarter, date, graphs_pk: [index + 1] },
    }))
    const allGraphs = Object.fromEntries(['5', '3', '4', '2', '1'].map((score, i) =>
        [i + 1, { ...column, scores: { 1: { score, note: '' } } }]))
    localStorage.setItem('schoolYear', '2026')
    jest.mocked(axios.get).mockResolvedValueOnce({ data: { result: {
        ...journal, allLessons: lessons, allGraphs,
        allClasses: [{ pk: 2, fields: { title: '11А' } }],
        finalGrades: { '2026:2:3:s2': { 1: 5 } },
    } } })
    render(<JournalProvider><App /></JournalProvider>)
    expect(await screen.findByText('4,00')).toBeTruthy()
    expect(screen.getByText('Средний')).toBeTruthy()
    expect(screen.queryByLabelText('Четверть для новых занятий')).toBeNull()
    expect(screen.queryByText('Итог')).toBeNull()
    expect(screen.queryByLabelText(/Итог ·/)).toBeNull()
    fireEvent.click(screen.getByText('2 семестр'))
    expect(screen.getByText('3,00')).toBeTruthy()
    fireEvent.click(screen.getByText('1 семестр'))
    expect(screen.getByText('4,00')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Учебный год'), { target: { value: '2025' } })
    expect(screen.getByText('1,00')).toBeTruthy()
    expect(axios.post).not.toHaveBeenCalled()
})

test('занятие предупреждает о контрольной работе на следующем занятии', async () => {
    const fields = journal.allLessons[0].fields
    jest.mocked(axios.get).mockResolvedValueOnce({ data: { result: {
        ...journal,
        allLessons: [
            { pk: 10, fields: { ...fields, date: '2026-09-10', graphs_pk: [8] } },
            { pk: 11, fields: { ...fields, date: '2026-09-11', description: 'Карантин', graphs_pk: [] } },
            { pk: 12, fields: { ...fields, date: '2026-11-12', quarter: 2, graphs_pk: [9] } },
            { pk: 13, fields: { ...fields, date: '2026-09-09', graphs_pk: [9] } },
        ],
        allGraphs: { 8: column, 9: { ...column, label: 'К/Р' } },
    } } })
    render(<JournalProvider><App /></JournalProvider>)
    const date = await screen.findByRole('button', { name: '10.09' })
    expect(screen.queryByRole('img', { name: 'На следующем занятии контрольная работа' })).toBeNull()
    expect(date.title).toBe('Контрольная работа · 12.11')
    fireEvent.click(date)
    expect(screen.getByText('На следующем занятии будет контрольная работа. Рекомендуется провести практическую работу')).toBeTruthy()
    expect(screen.getByText('Рекомендуется провести работу над ошибками')).toBeTruthy()
    expect(screen.getByText('12.11', { selector: 'time' })).toBeTruthy()
    expect(axios.post).not.toHaveBeenCalled()
})

test('название графы можно изменить до восьми символов', async () => {
    jest.mocked(axios.post).mockResolvedValueOnce({ data: { result: { included: false, topics: [], selected: [] } } })
    jest.mocked(axios.post).mockResolvedValueOnce({ data: { result: null } })
    render(<JournalProvider><App /></JournalProvider>)
    fireEvent.click(await screen.findByRole('button', { name: 'Р/У' }))
    const label = screen.getByDisplayValue('Р/У') as HTMLTextAreaElement
    expect(await screen.findByRole('checkbox', { name: 'Учитывать в анализе контрольных работ' })).toBeTruthy()
    expect(label.maxLength).toBe(8)
    fireEvent.change(label, { target: { value: 'Контроль' } })
    fireEvent.blur(label)
    await waitFor(() => expect(axios.post).toHaveBeenCalledWith('/interface/update_graph_label', {
        lesson_pk: 10, graph_pk: 8, value: 'Контроль',
    }))
    expect(await screen.findByRole('button', { name: 'Контроль' })).toBeTruthy()
})

test.each([[1, 2], [2, 3]])('создание занятия в семестре %i без ручного выбора четверти', async (semester, quarter) => {
    const lesson = journal.allLessons[0]
    const latest = { ...lesson, fields: { ...lesson.fields, quarter: 2, date: '2026-11-10' } }
    localStorage.setItem('schoolYear', '2026')
    jest.mocked(axios.get).mockResolvedValueOnce({ data: { result: {
        ...journal, allLessons: [latest], allClasses: [{ pk: 2, fields: { title: '10А' } }],
    } } })
    jest.mocked(axios.post).mockResolvedValueOnce({ data: { result: {
        pk: 11, fields: { ...lesson.fields, date: '2027-01-01', quarter, graphs_pk: [] },
    } } })
    render(<JournalProvider><App /></JournalProvider>)
    fireEvent.click(await screen.findByText(`${semester} семестр`))
    fireEvent.click(screen.getByRole('button', { name: 'Добавить занятие' }))
    expect(await screen.findByPlaceholderText('Фактическая тема')).toBeTruthy()
    expect(axios.post).toHaveBeenCalledWith('/interface/create_lesson', { subject_pk: 3, class_pk: 2, quarter })
})

test('закрытие подтверждения сохраняет задание, удаление требует явного выбора', async () => {
    const lesson = journal.allLessons[0]
    const task = { uuid: 't', text: 'Пример', answer: '', student_fullname: '', yokes: {} }
    jest.mocked(axios.get).mockResolvedValueOnce({ data: { result: {
        ...journal, allLessons: [{ ...lesson, fields: { ...lesson.fields, tasks: [task] } }],
    } } })
    jest.mocked(axios.post).mockResolvedValueOnce({ data: { result: null } })
    render(<JournalProvider><App /></JournalProvider>)
    fireEvent.click(await screen.findByText('10.09'))
    fireEvent.click(screen.getByLabelText('Удалить задание'))
    fireEvent.click(within(screen.getByLabelText('Подтверждение удаления')).getByLabelText('Закрыть'))
    expect(axios.post).not.toHaveBeenCalled()
    fireEvent.click(screen.getByLabelText('Удалить задание'))
    fireEvent.click(screen.getByText('Удалить'))
    await waitFor(() => expect(axios.post).toHaveBeenCalledWith('/interface/update_lesson_tasks',
        { lesson_pk: 10, value: [] }))
    expect(axios.post).toHaveBeenCalledTimes(1)
})

test('задание сохраняет ответ и баллы, в режиме обучения виден прогресс', async () => {
    Object.defineProperty(window, 'crypto', { configurable: true, value: { randomUUID: () => 'task1' } })
    jest.mocked(axios.post).mockResolvedValue({ data: { result: null } })
    render(<JournalProvider><App /></JournalProvider>)
    fireEvent.click(await screen.findByText('10.09'))
    fireEvent.click(screen.getByText('+ Добавить задание'))
    for (const [label, value] of [['Задание', '2 + 2'], ['Возможный ответ', '4']]) {
        fireEvent.blur(screen.getByPlaceholderText(label), { target: { value } })
    }
    fireEvent.blur(screen.getByLabelText('Баллы за Р/У'), { target: { value: '2' } })
    fireEvent.blur(screen.getByLabelText('Баллы за ОТВ'), { target: { value: '-1' } })
    const canvas = jest.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
    fireEvent.click(screen.getByLabelText('Режим обучения'))
    await screen.findByRole('button', { name: 'Танец Пеппы' })
    canvas.mockRestore()
    expect(screen.getAllByLabelText('Прикрепить файл')).toHaveLength(1)
    expect(screen.getByText('Как продолжим занятие?')).toBeTruthy()
    expect(screen.queryByText('Проверяем сданные работы')).toBeNull()
    let count = 0
    while (!screen.queryByRole('button', { name: /Задание 1 ·/ }) && count < 20) {
        fireEvent.click(screen.getByRole('button', { name: 'Выполнено' }))
        count++
    }
    expect(screen.queryByRole('checkbox', { name: 'Получаем д/з' })).toBeNull()
    expect(screen.queryByPlaceholderText('Домашнее задание')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /Задание 1 ·/ }))
    fireEvent.change(screen.getByLabelText('Начислить баллы ученику'), { target: { value: 'Ученик Тест' } })
    expect(screen.getByText('+2')).toBeTruthy()
    expect(screen.getByText('-1')).toBeTruthy()
    await waitFor(() => expect(axios.post).toHaveBeenLastCalledWith('/interface/update_lesson_tasks', {
        lesson_pk: 10, value: [{ uuid: 'task1', text: '2 + 2', answer: '4', student_fullname: 'Ученик Тест',
            recipient_ids: { 'Ученик Тест': 1 },
            yokes: { 'Р/У': '+2', 'ОТВ': '-1' } }],
    }))
    expect(screen.getByRole('progressbar').getAttribute('aria-valuenow')).toBe(String(count))
    expect(screen.getByRole('button', { name: 'Выполнено' })).toBeTruthy()
    fireEvent.click(screen.getByText('Ученик Тест ×'))
    expect(screen.queryByText('+2')).toBeNull()
})

test('крестик удаляет только выбранное вложение, а имя ведёт к файлу', async () => {
    const lesson = journal.allLessons[0]
    jest.mocked(axios.get).mockResolvedValueOnce({ data: { result: {
        ...journal,
        allLessons: [{ ...lesson, fields: { ...lesson.fields, files_pk: [51, 52] } }],
        allFiles: { 51: { file: 'План #1.pdf' }, 52: { file: 'Схема.pdf' } },
    } } })
    jest.mocked(axios.post).mockResolvedValueOnce({ data: { result: true } })
    render(<JournalProvider><App /></JournalProvider>)
    fireEvent.click(await screen.findByRole('button', { name: '10.09' }))
    const link = screen.getByRole('link', { name: 'План #1.pdf' })
    expect(link.getAttribute('href')).toBe('/mediafiles/' + encodeURIComponent('План #1.pdf'))
    expect(link.getAttribute('target')).toBe('_blank')
    expect(axios.post).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Удалить файл План #1.pdf' }))
    await waitFor(() => expect(screen.queryByText('План #1.pdf')).toBeNull())
    expect(screen.getByRole('link', { name: 'Схема.pdf' })).toBeTruthy()
    expect(axios.post).toHaveBeenCalledTimes(1)
    expect(axios.post).toHaveBeenCalledWith('/interface/delete_lesson_file', { file_pk: 51, lesson_pk: 10 })
})

test('файлы ДЗ добавляются и удаляются отдельно от материалов урока', async () => {
    const lesson = journal.allLessons[0]
    jest.mocked(axios.get).mockResolvedValueOnce({ data: { result: {
        ...journal, allLessons: [{ ...lesson, fields: { ...lesson.fields, files_pk: [51] } }],
        allFiles: { 51: { file: 'План.pdf' } },
    } } })
    jest.mocked(axios.post).mockResolvedValueOnce({ data: { result: [{ pk: 52, fields: { file: 'Задачи.pdf' } }] } })
        .mockResolvedValueOnce({ data: { result: null } })
    render(<JournalProvider><App /></JournalProvider>)
    fireEvent.click(await screen.findByRole('button', { name: '10.09' }))
    const files = within(screen.getByRole('group', { name: 'Файлы домашнего задания' }))
    fireEvent.change(files.getByLabelText('Прикрепить файл домашнего задания'), {
        target: { files: [new File(['test'], 'Задачи.pdf')] },
    })
    expect(await files.findByRole('link', { name: 'Задачи.pdf' })).toBeTruthy()
    expect(axios.post).toHaveBeenCalledWith('/interface/upload_homework_files', expect.any(FormData))
    expect(files.queryByText('План.pdf')).toBeNull()
    fireEvent.click(files.getByRole('button', { name: 'Удалить файл Задачи.pdf' }))
    await waitFor(() => expect(files.queryByText('Задачи.pdf')).toBeNull())
    expect(axios.post).toHaveBeenCalledWith('/interface/delete_homework_file', { file_pk: 52, lesson_pk: 10 })
    expect(screen.getByRole('link', { name: 'План.pdf' })).toBeTruthy()
})

test('последний шаг снимает подсветку даты, класса и предмета', async () => {
    jest.useFakeTimers().setSystemTime(new Date('2026-09-11'))
    const canvas = jest.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
    try {
        jest.mocked(axios.post).mockResolvedValue({ data: { result: null } })
        render(<JournalProvider><App /></JournalProvider>)
        const date = await screen.findByText('10.09')
        const targets = [date, screen.getByText('Предмет'), screen.getByText('7А')]
        expect(targets.every(el => el.hasAttribute('data-unfinished'))).toBe(true)
        fireEvent.click(date)
        fireEvent.click(screen.getByLabelText('Режим обучения'))
        await screen.findByText('Выполнено')
        for (let i = 0; i < 25 && screen.queryByText('Выполнено'); i++) {
            fireEvent.click(screen.getByText('Выполнено'))
        }
        expect(screen.getByText('Все пункты пройдены')).toBeTruthy()
        fireEvent.click(screen.getByText(/К редактору/))
        await screen.findByLabelText('Режим обучения')
        fireEvent.click(screen.getByLabelText('Закрыть'))
        expect([screen.getByText('10.09'), screen.getByText('Предмет'), screen.getByText('7А')]
            .some(el => el.hasAttribute('data-unfinished'))).toBe(false)
    } finally {
        canvas.mockRestore()
        jest.useRealTimers()
    }
})

test('индивидуальное выполнение в другом порядке не продвигает весь класс', async () => {
    const tasks = ['Первое', 'Второе'].map(text => ({
        uuid: text, text, answer: '', student_fullname: '', yokes: {}
    }))
    const lesson = journal.allLessons[0]
    const data = { ...journal, allLessons: [{ ...lesson, fields: { ...lesson.fields, tasks } }] }
    jest.mocked(axios.get).mockResolvedValueOnce({ data: { result: data } })
    jest.mocked(axios.post).mockResolvedValue({ data: { result: null } })
    const canvas = jest.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
    render(<JournalProvider><App /></JournalProvider>)
    fireEvent.click(await screen.findByText('10.09'))
    fireEvent.click(screen.getByLabelText('Режим обучения'))
    await screen.findByText('Выполнено')
    for (let i = 0; i < 20 && !screen.queryByText('Задания'); i++) fireEvent.click(screen.getByText('Выполнено'))
    fireEvent.click(screen.getByText('Задания'))
    const progress = screen.getByRole('progressbar').getAttribute('aria-valuenow')
    fireEvent.change(screen.getByLabelText(/Быстрое самостоятельное/), { target: { value: '1' } })
    fireEvent.change(screen.getByLabelText(/Обязательное задание/), { target: { value: 'Второе' } })
    fireEvent.click(screen.getByText('Подтвердить выполнение'))
    expect(screen.getByText('Задание №1 · Первое')).toBeTruthy()
    fireEvent.click(screen.getByText('Подтвердить выполнение'))
    expect(screen.getByText('Обязательные задания выполнены')).toBeTruthy()
    expect(screen.queryByText('Дополнительное задание')).toBeNull()
    expect(screen.getByRole('progressbar').getAttribute('aria-valuenow')).toBe(progress)
    await waitFor(() => expect(axios.post).toHaveBeenLastCalledWith('/interface/update_lesson_tasks',
        { lesson_pk: 10, value: tasks.map(t => ({ ...t, independent: [1] })) }))
    canvas.mockRestore()
})
