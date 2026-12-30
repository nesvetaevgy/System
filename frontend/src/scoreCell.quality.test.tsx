import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { ScoreCell } from './components/table/ScoreCell'
import { watchGrades } from './components/navigation/portraitMotion'

test.each([false, true])('реакция на ручной ввод только после подтверждения (%s)', async saved => {
    const receive = jest.fn()
    const stop = watchGrades(receive)
    let finish!: (ok: boolean) => void
    const { input } = edit(() => new Promise<boolean>(resolve => { finish = resolve }))
    expect(receive).not.toHaveBeenCalled()
    await act(async () => { finish(saved) })
    stop()
    expect(receive.mock.calls).toEqual(saved ? [['4', input]] : [])
})

function edit(save: () => Promise<boolean>) {
    const cell = (score: string) => <ScoreCell lessonPk={1} graphPk={2} studentPk={3} label="Р/У"
        studentName="Тест" cell={{ score, note: '' }} save={save} />
    const { rerender } = render(cell('3'))
    const input = screen.getByRole('textbox') as HTMLInputElement
    input.focus()
    fireEvent.change(input, { target: { value: '4' } })
    fireEvent.keyDown(input, { key: 'Enter' })
    return { input, receive: (score: string) => rerender(cell(score)) }
}

test('при ошибке сохранения оценка возвращается к последнему сохранённому значению', async () => {
    const save = jest.fn().mockRejectedValueOnce(new Error('offline'))
    const { input } = edit(save)
    await waitFor(() => expect(input.value).toBe('3'))
    expect(save).toHaveBeenCalledTimes(1)
})

test.each(['успех', 'ошибка'])('поздний ответ (%s) не стирает следующий ввод в той же ячейке', async status => {
    let finish!: () => void
    const pending = new Promise<boolean>((resolve, reject) => {
        finish = () => status === 'успех' ? resolve(true) : reject(new Error('offline'))
    })
    let finishSecond!: (saved: boolean) => void
    const second = new Promise<boolean>(resolve => { finishSecond = resolve })
    const save = jest.fn().mockReturnValueOnce(pending).mockReturnValueOnce(second)
    const { input, receive } = edit(save)
    input.focus()
    fireEvent.change(input, { target: { value: '5' } })
    await act(async () => { finish() })
    if (status === 'успех') receive('4')
    expect(input.value).toBe('5')
    fireEvent.keyDown(input, { key: 'Enter' })
    receive('5')
    await act(async () => { finishSecond(true) })
    expect(input.value).toBe('5')
    expect(save).toHaveBeenCalledTimes(2)
    expect(save).toHaveBeenLastCalledWith(1, 2, 'Р/У', 3, '5', false)
})

test.each(['Escape', 'Enter'])('%s во время сохранения не отправляет повторный запрос', async key => {
    let finish!: (saved: boolean) => void
    const pending = new Promise<boolean>(resolve => { finish = resolve })
    const save = jest.fn().mockReturnValue(pending)
    const { input, receive } = edit(save)
    input.focus()
    if (key === 'Escape') fireEvent.change(input, { target: { value: '5' } })
    fireEvent.keyDown(input, { key })
    expect(input.value).toBe('4')
    expect(save).toHaveBeenCalledTimes(1)
    receive('4')
    await act(async () => { finish(true) })
    expect(input.value).toBe('4')
    expect(save).toHaveBeenCalledTimes(1)
})
