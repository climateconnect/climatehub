from enum import Enum


class RequestStatus(Enum):
    PENDING = 1
    APPROVED = 2
    REJECTED = 3
    # Set by the requester. The value is used in a DB constraint; don't renumber.
    WITHDRAWN = 4


class MembershipTarget(Enum):
    ORGANIZATION = 1
    PROJECT = 2
