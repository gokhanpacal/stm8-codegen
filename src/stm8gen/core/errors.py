class Stm8GenError(Exception):
    """A problem the user can fix; carries one message per problem."""

    def __init__(self, *messages: str):
        super().__init__("\n".join(messages))
        self.messages = list(messages)
