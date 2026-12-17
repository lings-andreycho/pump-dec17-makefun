# Pump.fun 6H Paper Sprint (Dec 17)

![make.fun bounty](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123.svg)
![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/lings-andreycho/pump-dec17-makefun/rank.svg)
![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/lings-andreycho/pump-dec17-makefun/reward.svg)

Entri bounty make.fun oleh Green Line (@andrey-cho) untuk
[Pump.fun 6H Paper Sprint (Dec 17)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123).

Bot paper-trading deterministik: hanya koin dengan reserve SOL nyata,
minimal lima pembeli berbeda, aliran beli jelas di atas jual, masuk
saat kenaikan terkonfirmasi tapi belum parabolik, keluar di
take-profit, stop-loss, trailing, atau time stop. Satu tembakan per
mint, tidak mengejar ulang setelah exit.

## Cara jalan

```sh
python3 main.py
```

Membaca hello/batch JSON per baris dari stdin, membalas orders.
Tanpa dependensi, tanpa jaringan. Repo publik, satu commit.
