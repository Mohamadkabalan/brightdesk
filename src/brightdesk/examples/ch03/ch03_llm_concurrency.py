def slow_responder(messages: list[Message], system: str | None) -> str:
    """Pretend to be a model that takes 0.1 s per answer."""
    time.sleep(0.1)  # A real LLMClient.complete() blocks on the network like this
    return "billing" if "charged" in messages[-1].content.lower() else "other"


async def main() -> None:
    llm = FakeLLM(responder=slow_responder)  # The full fake from Chapter 6 (sync, like real ones)
    tickets = load_ticket_rows()  # The 20 tickets from data/tickets.jsonl

    def classify(ticket: dict) -> LLMResponse:  # One blocking call per ticket
        return llm.complete([Message.user(ticket["subject"])], system="Classify.", max_tokens=5)

    started = time.perf_counter()
    responses = await run_bounded(classify, tickets, max_concurrency=5)  # 5 threads at a time
    elapsed = time.perf_counter() - started
    print(f"{len(responses)} answers in {elapsed:.1f}s; first: {responses[0].text!r}")


if __name__ == "__main__":
    asyncio.run(main())
