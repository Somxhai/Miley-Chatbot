# Mock data for quick manual tests (Thai catalog-style examples)

SAMPLE_EVIDENCE = [
    {
        "id": "SKU-123",
        "product_model": "เลย์ รสคลาสสิก 50g",
        "in_stock": True,
        "qty": 12,
        "price": 2000,          # price in THB (e.g., 20.00 -> 2000 satang if needed)
        "currency": "THB"
    },
    {
        "id": "SKU-456",
        "product_model": "โออิชิ ฮันนี่เลมอน 500ml",
        "in_stock": True,
        "qty": 20,
        "price": 2500,
        "currency": "THB"
    },
    {
        "id": "SKU-789",
        "product_model": "เอส โคล่า 550ml",
        "in_stock": False,
        "qty": 0,
        "price": 1500,
        "currency": "THB"
    }
]

SAMPLE_ENTITIES = [
    {"type": "product_model", "value": "เลย์ รสคลาสสิก", "confidence": 0.85},
    {"type": "product_model", "value": "โออิชิ ฮันนี่เลมอน", "confidence": 0.83},
]

SAMPLE_LAST_TURNS = [
    "มีเลย์ไหม?",
    "อยากได้รสนั้น ราคาประมาณเท่าไหร่"
]
