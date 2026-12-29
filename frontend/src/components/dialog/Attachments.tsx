import { ChangeEvent } from 'react'
import { File, Pk } from '../../types'
import { useJournal } from '../../useJournal'
import { fetchPost } from '../../utils'
import { InputFiles } from './DialogFields'

export function Attachments({ kind, pk, ids, update }: {
    kind: 'graph' | 'lesson' | 'homework'
    pk: Pk
    ids: Pk[]
    update: (change: (current: Pk[]) => Pk[]) => void
}) {
    const { allFiles, setAllFiles } = useJournal()

    async function upload(event: ChangeEvent<HTMLInputElement>) {
        const files = event.currentTarget.files
        if (!files?.length) return
        const data = new FormData()
        data.append(kind === 'graph' ? 'graph_pk' : 'lesson_pk', String(pk))
        Array.from(files).forEach((file, index) => data.append(`file_${index}`, file))
        event.currentTarget.value = ''
        const added = await fetchPost<File[]>(`upload_${kind}_files`, data)
        setAllFiles(current => {
            const next = { ...current }
            for (const file of added) next[file.pk] = file.fields
            return next
        })
        update(current => [...current, ...added.map(file => file.pk)])
    }

    async function remove(id: Pk) {
        await fetchPost(`delete_${kind}_file`, { file_pk: id, [kind === 'graph' ? 'graph_pk' : 'lesson_pk']: pk })
        // A legacy lesson file can also be linked to homework. Keep the shared
        // metadata until the next snapshot, removing only the selected link.
        update(current => current.filter(filePk => filePk !== id))
    }

    return <InputFiles
        label={kind === 'homework' ? 'Прикрепить файл домашнего задания' : 'Прикрепить файл'}
        allFiles={allFiles}
        filesPk={ids}
        onChange={upload}
        onDelete={remove}
    />
}
