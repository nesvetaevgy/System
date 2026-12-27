export function isLocal(host = window.location.hostname) {
    return host === '127.0.0.1' || host === 'localhost'
}

export function csrfToken() {
    return document.cookie.split(';').map(part => part.trim())
        .find(part => part.startsWith('csrftoken='))?.slice('csrftoken='.length) ?? ''
}

export function checkSession(status?: number) {
    if (status === 401) window.location.replace('/login/')
}
