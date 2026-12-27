import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { ScoreCell } from './components/table/ScoreCell'

// jsdom не реализует PointerEvent и открытие модального диалога.
function press(field: HTMLInputElement, pointerType: 'touch' | 'mouse') {
    const event = new MouseEvent('pointerdown', { bubbles: true })
    Object.defineProperty(event, 'pointerType', { value: pointerType })
    fireEvent(field, event)
    expect(field.inputMode).toBe(pointerType === 'touch' ? 'none' : 'text')
    field.focus()
    fireEvent.click(field)
}

const picker = { name: 'Выбор оценки' }
const original = HTMLDialogElement.prototype.showModal
beforeEach(() => {
    HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
})
afterEach(() => {
    HTMLDialogElement.prototype.showModal = original
})

function setupCell() {
    const save = jest.fn().mockResolvedValue(true)
    render(<ScoreCell lessonPk={10} graphPk={8} label="Р/У" studentPk={1}
        studentName="Тест" cell={{ score: '3', note: '' }} save={save} />)
    const field = screen.getByRole('textbox') as HTMLInputElement
    press(field, 'touch')
    expect(screen.getByRole('dialog', picker)).toBeTruthy()
    expect(save).not.toHaveBeenCalled()
    return { field, save }
}

test('отмена касания сохраняет оценку, мышь возвращает обычный ввод', () => {
    const { field, save } = setupCell()
    fireEvent.click(screen.getByRole('button', { name: 'Отмена' }))
    expect(screen.queryByRole('dialog', picker)).toBeNull()
    press(field, 'mouse')
    expect(screen.queryByRole('dialog', picker)).toBeNull()
    expect(field.value).toBe('3')
    expect(save).not.toHaveBeenCalled()
})

test.each([['5', '5'], ['Н', 'Н'], ['Очистить', '']])(
    'после касания действие «%s» сохраняется ровно один раз', async (button, value) => {
        const { save } = setupCell()
        fireEvent.click(screen.getByRole('button', { name: button }))
        await waitFor(() => expect(screen.queryByRole('dialog', picker)).toBeNull())
        expect(save.mock.calls).toEqual([[10, 8, 'Р/У', 1, value, false]])
    },
)
