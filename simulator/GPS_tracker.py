import time
import random
import json

print("=== Mengaktifkan Simulasi GPS Bus Baraya ===")
print("ID Bus: BARAYA-001 | Rute: Surapati (Bandung) -> Jakarta\n")

# Koordinat awal (Titik fiktif sekitar Pool Surapati)
lat = -6.899
lon = 107.619

try:
    while True:
        # Pura-puranya bus sedang bergerak (koordinat berubah sedikit demi sedikit)
        lat += random.uniform(-0.0005, 0.0005)
        lon += random.uniform(-0.0005, 0.0005)

        # Membungkus data dalam format JSON
        paket_data = {
            "id_armada": "BARAYA-001",
            "koordinat": {
                "latitude": round(lat, 5),
                "longitude": round(lon, 5)
            },
            "status": "berjalan"
        }

        # Menampilkan data di layar (Nanti bagian ini diganti jadi pengiriman HTTP POST ke server)
        print(f"[SIMULASI PENGIRIMAN] Data: {json.dumps(paket_data)}")
        
        # Jeda 3 detik sebelum mengirim titik GPS berikutnya
        time.sleep(3)

except KeyboardInterrupt:
    print("\nSimulasi GPS dihentikan secara manual.")
