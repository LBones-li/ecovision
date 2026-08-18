import { setupWorker } from 'msw/browser'

import { handlers, realtimeSocket } from './handlers'

export const worker = setupWorker(...handlers, realtimeSocket)
