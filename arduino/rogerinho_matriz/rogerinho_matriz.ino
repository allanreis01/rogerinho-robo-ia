/*
 * Rogerinho - Sketch da Matriz de LED MAX7219 (FC16 4-em-1, 32x8)
 *
 * Cole aqui o sketch completo gravado no seu Arduino Uno R3 para abrir
 * diretamente na Arduino IDE (mesmo nome da pasta e do arquivo).
 *
 * Configuracao esperada:
 *   - Placa: Arduino Uno R3 (ou compativel)
 *   - Biblioteca: MD_MAX72XX (hardware type: FC16_HW, 4 modulos)
 *   - Ligacao:
 *       VCC -> 5V
 *       GND -> GND
 *       DIN -> D11
 *       CS  -> D10
 *       CLK -> D13
 *   - Comunicacao Serial: 9600 baud
 *     - 37 comandos ASCII de 1 caractere
 *     - Skins de olhos: '!0' (rogerinho), '!1' (jarvis), '!2' (hype), '!3' (zoeira)
 *     - Banners customizados: '#TEXTO\n'
 */

byte skinAtual = 0; // 0=rogerinho, 1=jarvis, 2=hype, 3=zoeira

void aplicarSkinSerial(char d) {
  if (d >= '0' && d <= '3') {
    skinAtual = (byte)(d - '0');
  }
}

void processarComandoSerial() {
  if (!Serial.available()) return;
  char c = Serial.read();
  if (c == '!') {
    unsigned long t0 = millis();
    while (!Serial.available() && (millis() - t0) < 50) {}
    if (Serial.available()) {
      aplicarSkinSerial(Serial.read());
    }
    return;
  }
  // Cole aqui o restante do parser de comandos e banners ('#TEXTO\n') do firmware atual.
}

void setup() {
  Serial.begin(9600);
  // Cole aqui o setup() da matriz MAX7219 do firmware atual.
}

void loop() {
  processarComandoSerial();
  // Cole aqui o loop() de animacoes usando skinAtual do firmware atual.
}
