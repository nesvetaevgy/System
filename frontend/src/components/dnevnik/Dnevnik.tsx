import { useDiary } from './useReview'
import './Dnevnik.css'
export { DiaryProvider, useDiary } from './useReview'
export { Review } from './Review'

export default function Dnevnik() {
    const { busy, applying, sync, selected, missing, themes, removals, tasks } = useDiary()
    const title = 'Загрузить изменения из Дневник.ру'

    return <button
        type="button"
        className="diary-sync"
        aria-label={title}
        title={title}
        aria-busy={busy}
        disabled={busy || applying || selected.length + missing.length + themes.length + removals.length + tasks.length > 0}
        onClick={sync}
    >
        {busy ? 'Загрузка…' : 'Дневник.ру'}
    </button>
}
