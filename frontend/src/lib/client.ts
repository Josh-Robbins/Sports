import { createClient, type CallOptions } from "@connectrpc/connect"
import { createConnectTransport } from "@connectrpc/connect-web"

import { ControlService } from "../gen/live/v1/control_pb"
import { AuthService, BoardService, OpsService } from "../gen/live/v1/services_pb"

const transport = createConnectTransport({
  baseUrl: window.location.origin,
  useBinaryFormat: false
})

export const boardClient = createClient(BoardService, transport)
export const opsClient = createClient(OpsService, transport)
export const authClient = createClient(AuthService, transport)
export const controlClient = createClient(ControlService, transport)

/** Commands need this header. A cross-site form cannot set it. */
export const writeOptions: CallOptions = {
  headers: { "X-Live-Request": "1" }
}
