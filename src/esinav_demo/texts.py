"""Turkish wording shown to proctors (one place, so the vocabulary stays consistent)."""

VIOLATION_TEXT = {
    "USER_MISSING": "Öğrenci kamerada görünmüyor",
    "MULTIPLE_FACES": "Kamerada birden fazla kişi var",
    "IDENTITY_MISMATCH": "Kameradaki kişi kayıtlı öğrenciyle uyuşmuyor",
    "SPOOFING_ATTEMPT": "Kameraya fotoğraf veya ekran tutuluyor olabilir",
    "STREAM_INTERRUPTED": "Kamera görüntüsü kesildi",
}

WARNING_TEXT = {
    "LOW_LIGHT": "Ortam çok karanlık",
    "LOOKING_AWAY": "Uzun süre ekrandan başka yere bakıyor",
}

STATE_TEXT = {
    "CREATED": "Bağlanması bekleniyor",
    "VERIFYING": "Kimlik doğrulanıyor",
    "VERIFICATION_FAILED": "Kimlik doğrulanamadı",
    "VERIFIED": "Doğrulandı, sınavı başlatmadı",
    "MONITORING": "Sınavda",
    "ENDED": "Oturum kapandı",
}

REASON_TEXT = {
    "STREAM_CONNECTED": "kamera bağlandı",
    "STREAM_RECONNECTED": "kamera yeniden bağlandı, kimlik tekrar doğrulanıyor",
    "VERIFIED": "",
    "REVERIFIED": "yeniden doğrulandı",
    "MONITORING_STARTED": "",
    "RETRY": "gözetmen izni",
    "EXAM_FINISHED": "sınav teslim edildi",
    "PROCTOR_ENDED": "gözetmen sonlandırdı",
    "EXAM_CANCELLED": "sınav iptal edildi",
    "IDLE_TIMEOUT": "uzun süre bağlantı yok",
    "SERVER_SHUTDOWN": "sunucu kapandı",
    "TIMEOUT_NO_MATCH": "yüz resmi fotoğrafla eşleşmedi",
    "TIMEOUT_NO_FACE": "kamerada net bir yüz görülmedi",
    "TIMEOUT_LOW_LIGHT": "ortam çok karanlıktı",
    "LIVENESS_FAILED": "canlılık kontrolü geçilemedi",
}

CLIENT_EVENT_TEXT = {
    "CAMERA_PERMISSION_DENIED": "Kamera izni verilmedi",
    "CAMERA_NOT_FOUND": "Kamera bulunamadı",
    "CAMERA_ENDED": "Kamera kapatıldı",
    "PAGE_HIDDEN": "Sınav sekmesinden ayrıldı",
    "PAGE_VISIBLE": "Sınav sekmesine döndü",
    "WINDOW_BLUR": "Sınav penceresinden çıktı",
    "WINDOW_FOCUS": "Sınav penceresine döndü",
}

EXAM_EVENT_TEXT = {
    "FULLSCREEN_EXIT": "Tam ekrandan çıktı",
    "FULLSCREEN_ENTER": "Tam ekrana geçti",
    "COPY": "Kopyalama denedi",
    "PASTE": "Yapıştırma denedi",
    "CONTEXT_MENU": "Sağ tık menüsünü açtı",
}
