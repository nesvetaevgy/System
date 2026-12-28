import { useDiary } from './useReview'
import './Dnevnik.css'
export { DiaryProvider, useDiary } from './useReview'
export { Review } from './Review'

export default function Dnevnik() {
    const { busy, applying, sync, selected, missing, themes } = useDiary()
    const title = 'Загрузить изменения из Дневник.ру'

    return <button
        type="button"
        className="diary-sync"
        aria-label={title}
        title={title}
        aria-busy={busy}
        disabled={busy || applying || selected.length > 0 || missing.length > 0 || themes.length > 0}
        onClick={sync}
    >
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor"
            strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" aria-hidden="true">
            <path d="M20 6v5h-5M4 18v-5h5M4.6 8a8 8 0 0 1 14.8 1.2L20 11M4 13l.6 1.8A8 8 0 0 0 19.4 16" />
        </svg>
        {busy ? 'Загрузка…' : 'Дневник.ру'}
    </button>
}
