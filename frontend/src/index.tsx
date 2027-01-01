import axios from 'axios'
import { checkSession } from './session'
import ReactDOM from 'react-dom/client'
import App from './App'
import { PairedScanner } from './components/dialog/Papers'
import { JournalProvider } from './useJournal'
import './index.css'
import './windows98.css'

axios.defaults.xsrfCookieName = 'csrftoken'
axios.defaults.xsrfHeaderName = 'X-CSRFToken'
axios.interceptors.response.use(undefined, error => {
    checkSession(error.response?.status)
    return Promise.reject(error)
})

const root = ReactDOM.createRoot(
    document.getElementById('root') as HTMLElement
)

root.render(
    <JournalProvider><App /><PairedScanner /></JournalProvider>
)
