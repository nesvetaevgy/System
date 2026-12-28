import { ChangeEvent } from 'react'
import { Graph, Lesson, Pk } from '../../types'
import { useJournal } from '../../useJournal'
import { fetchPost, formatDate } from '../../utils'
import { Attachments } from './Attachments'
import { InputText, Label } from './DialogFields'

export function DialogBigGraph({ lesson, graphPk }: { lesson: Lesson, graphPk: Pk }) {
    const { allGraphs, setAllGraphs } = useJournal()
    const graph = allGraphs[graphPk]

    function update(change: (current: Graph['fields']) => Partial<Graph['fields']>) {
        setAllGraphs(current => current[graphPk] ? {
            ...current,
            [graphPk]: { ...current[graphPk], ...change(current[graphPk]) },
        } : current)
    }

    async function saveLabel(event: ChangeEvent<HTMLTextAreaElement>) {
        const input = event.currentTarget
        const raw = input.value.trim()
        const value = raw === 'ИКР' ? 'ИК/Р' : raw
        input.value = value || graph.label
        if (!value) return
        if (value === graph.label) return
        try {
            await fetchPost('update_graph_label', { lesson_pk: lesson.pk, graph_pk: graphPk, value })
        } catch {
            if (input.value === value) input.value = graph.label
            return
        }
        update(() => ({ label: value }))
    }

    return <>
        <Label label={formatDate(lesson.fields.date)} />
        <InputText label="Название графы" defaultValue={graph.label} maxLength={8} important onBlur={saveLabel} />
        <Attachments
            kind="graph"
            pk={graphPk}
            ids={graph.files_pk}
            update={change => update(fields => ({ files_pk: change(fields.files_pk) }))}
        />
    </>
}
