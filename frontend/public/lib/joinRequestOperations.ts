import { apiRequest } from "./apiOperations";

// Dispatched on window after a request was decided, so other views can refresh.
export const JOIN_REQUESTS_CHANGED_EVENT = "join-requests-changed";

export type JoinRequestStatus = "pending" | "approved" | "rejected" | "withdrawn";

export type JoinRequestUserStub = {
  url_slug: string;
  first_name: string;
  last_name: string;
  image?: string;
  location?: string;
};

export type JoinRequestDetail = {
  id: number;
  user_profile: JoinRequestUserStub;
  message: string;
  requested_at: string;
  request_status: JoinRequestStatus;
  // when the request left pending: approved, rejected or withdrawn
  decided_at: string | null;
  // true if the viewer is a project admin
  is_admin: boolean;
  // only present for project admins
  decided_by?: JoinRequestUserStub | null;
  // only present for project admins; null until an admin responded
  response_chat_uuid?: string | null;
};

export async function getJoinRequest(
  urlSlug: string,
  requestId: number | string,
  locale: string,
  token?: string
): Promise<JoinRequestDetail> {
  const resp = await apiRequest<JoinRequestDetail>({
    method: "get",
    url: `/api/projects/${urlSlug}/join_requests/${requestId}/`,
    locale: locale as any,
    token,
  });
  return resp.data;
}

export async function decideJoinRequest(
  urlSlug: string,
  requestId: number | string,
  action: "approve" | "reject",
  locale: string,
  token?: string
) {
  return apiRequest({
    method: "post",
    url: `/api/projects/${urlSlug}/request_membership/${action}/${requestId}/`,
    locale: locale as any,
    token,
    payload: {},
  });
}

export async function respondToJoinRequest(
  urlSlug: string,
  requestId: number | string,
  locale: string,
  token?: string
): Promise<{ chat_uuid: string; created: boolean }> {
  const resp = await apiRequest<{ chat_uuid: string; created: boolean }>({
    method: "post",
    url: `/api/projects/${urlSlug}/request_membership/${requestId}/respond/`,
    locale: locale as any,
    token,
    payload: {},
  });
  return resp.data;
}

// Only the requester can withdraw their own pending request; 409 if it isn't pending.
export async function withdrawJoinRequest(
  urlSlug: string,
  requestId: number | string,
  locale: string,
  token?: string
) {
  return apiRequest({
    method: "post",
    url: `/api/projects/${urlSlug}/request_membership/${requestId}/withdraw/`,
    locale: locale as any,
    token,
    payload: {},
  });
}
