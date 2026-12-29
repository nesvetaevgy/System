import { Graphs, Pk, Score } from './types'

export type ScoreUpdate = { graph_pk: Pk, score: Score }

const SCORE_TONES: Record<string, string> = {
    '5': 'blue',
    '4': 'green',
    '3': 'yellow',
    '2': 'red',
    '1': 'red',
    'Б': 'reason',
    'П': 'reason',
    'Д': 'reason',
    'О': 'late',
    'Н': 'no-reason',
    '-': 'no-reason',
    '−': 'no-reason',
    '+': 'mark',
}

export function scoreTone(value: string): string {
    return SCORE_TONES[value.toUpperCase()] ?? (/[а-яёa-z]/i.test(value) ? 'mark' : '')
}

export function applyScores(graphs: Graphs, changes: ScoreUpdate[]): Graphs {
    let next = graphs
    for (const { graph_pk, score } of changes) {
        const graph = next[graph_pk]
        if (!graph) continue
        const { student_pk, ...cell } = score.fields
        const previous = graph.scores[student_pk]
        if (previous?.score === cell.score && previous.note === cell.note) continue
        if (next === graphs) next = { ...graphs }
        if (graph === graphs[graph_pk]) {
            next[graph_pk] = { ...graph, scores: { ...graph.scores } }
        }
        next[graph_pk].scores[student_pk] = cell
    }
    return next
}
