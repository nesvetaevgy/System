import { applyScores } from './scores'

test('повторный ответ не меняет ссылки, несколько правок сохраняют исходные данные', () => {
    const first = { score: '4', note: '' }
    const graph = { label: 'ОТВ', note: '', files_pk: [], scores: { 1: first } }
    const graphs = { 7: graph, 8: { ...graph } }
    const change = (student_pk: number, score: string) => ({
        graph_pk: 7, score: { pk: student_pk, fields: { student_pk, score, note: '' } },
    })
    expect(applyScores(graphs, [change(1, '4')])).toBe(graphs)
    const result = applyScores(graphs, [change(1, '5'), change(2, '3')])
    expect(result[8]).toBe(graphs[8])
    expect(result[7].scores[1].score).toBe('5')
    expect(result[7].scores[2].score).toBe('3')
    expect(graph.scores).toEqual({ 1: { score: '4', note: '' } })
})
