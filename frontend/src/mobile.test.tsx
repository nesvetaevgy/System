import { fireEvent, render, screen } from '@testing-library/react'
import { csrfToken, isLocal } from './session'
import { ScorePicker } from './components/table/ScorePicker'
import { diaryRequest } from './components/dnevnik/diaryApi'

test('кнопки локальных сервисов разрешены только на компьютере журнала', () => {
    expect(isLocal('127.0.0.1')).toBe(true)
    expect(isLocal('localhost')).toBe(true)
    expect(isLocal('localhost.example.net')).toBe(false)
    expect(isLocal('example.ngrok-free.app')).toBe(false)
})

test('служебный fetch передаёт актуальный токен Django', async () => {
    const original = window.fetch
    const api = jest.fn(async (_url: string, _config: RequestInit) => ({
        ok: true, headers: { get: () => 'application/json' }, json: async () => ({ ok: true }),
    }))
    window.fetch = api as unknown as typeof fetch
    try {
        document.cookie = 'csrftoken=test-token'
        expect(csrfToken()).toBe('test-token')
        await diaryRequest('test', 'status')
        expect(api.mock.calls[0][1].headers).toMatchObject({ 'X-CSRFToken': 'test-token' })
    } finally {
        document.cookie = 'csrftoken=; Max-Age=0'
        window.fetch = original
    }
})

test.each([['5', '5'], ['Н', 'Н'], ['Очистить', ''], ['Отмена', undefined]])(
    'панель оценок передаёт только выбранное действие %s', (button, expected) => {
        const close = jest.fn()
        const original = HTMLDialogElement.prototype.showModal
        HTMLDialogElement.prototype.showModal = function () { this.open = true }
        try {
            render(<ScorePicker name="Тест" label="Р/У" date="15.09" score="3" close={close} />)
            fireEvent.click(screen.getByRole('button', { name: button as string }))
            expect(close.mock.calls).toEqual(expected === undefined ? [[]] : [[expected]])
        } finally {
            HTMLDialogElement.prototype.showModal = original
        }
    },
)
