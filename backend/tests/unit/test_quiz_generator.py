from app.ml.content.quiz_generator import BookQuizGenerator


def test_book_quiz_generator_extracts_verifiable_mcqs():
    generator = BookQuizGenerator()
    topics = [
        {"id": "t1", "label": "Virtual Memory & Paging", "keywords": "virtual memory, paging, page table"},
        {"id": "t2", "label": "TCP Congestion & Flow", "keywords": "congestion window, tcp, packet loss"},
    ]
    chunks_by_topic = {
        "t1": [
            {
                "id": "c1",
                "document_id": "d1",
                "page_number": 42,
                "text_content": (
                    "Virtual Memory is a memory management capability that maps virtual addresses used by a program into physical addresses in hardware memory. "
                    "Page Replacement selects a victim frame to evict from main memory when a page fault occurs under full capacity. "
                    "Thrashing occurs when a process spends more time swapping pages between disk and memory than executing instructions."
                ),
            },
            {
                "id": "c2",
                "document_id": "d1",
                "page_number": 45,
                "text_content": (
                    "Translation Lookaside Buffer is a hardware cache inside the memory management unit that accelerates virtual-to-physical address translation. "
                    "Segmentation divides the logical address space into variable-length logical units such as code, stack, and heap segments."
                ),
            },
        ],
        "t2": [
            {
                "id": "c3",
                "document_id": "d1",
                "page_number": 110,
                "text_content": (
                    "Congestion Control prevents senders from overwhelming intermediate network routers by dynamically adjusting transmission rates. "
                    "Sliding Window is a flow control protocol allowing a sender to transmit multiple packets before receiving an acknowledgment. "
                    "Slow Start increases the congestion window exponentially at the beginning of a TCP connection until packet loss or threshold occurs."
                ),
            },
            {
                "id": "c4",
                "document_id": "d1",
                "page_number": 114,
                "text_content": (
                    "Round Trip Time measures the duration required for a network packet to travel from source to destination and back again. "
                    "Packet Switching breaks application messages into discrete datagrams routed independently across shared communication links."
                ),
            },
        ],
    }
    doc_titles = {"d1": "Systems_Textbook.pdf"}

    questions = generator.generate_for_course(
        topics=topics,
        chunks_by_topic=chunks_by_topic,
        doc_titles=doc_titles,
        questions_per_topic=4,
    )

    assert len(questions) >= 4
    for q in questions:
        assert len(q["options"]) == 4
        assert len(set(q["options"])) == 4
        assert 0 <= q["correct_option_index"] < 4
        assert q["provenance"] == "extracted"
        assert "Systems_Textbook.pdf" in q["explanation"]
        assert "p. " in q["explanation"]
