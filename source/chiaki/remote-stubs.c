// SPDX-License-Identifier: LicenseRef-AGPL-3.0-only-OpenSSL
// Upvo remote: o helper fala com o Uso Remoto do próprio PS5, nunca pela PSN. As funções da
// conexão pela PSN que a biblioteca cita ficam aqui vazias; sem sessão da PSN nada as chama.
#include <netinet/in.h>
#include <chiaki/remote/holepunch.h>
#include <chiaki/remote/rudp.h>
ChiakiErrorCode chiaki_rudp_fini(ChiakiRudp rudp) { return CHIAKI_ERR_UNKNOWN; }
ChiakiErrorCode chiaki_rudp_send_ctrl_message(ChiakiRudp rudp, uint8_t *ctrl_message, size_t ctrl_message_size) { return CHIAKI_ERR_UNKNOWN; }
uint16_t chiaki_get_ps_ctrl_port(ChiakiHolepunchSession session) { return 0; }
void chiaki_rudp_print_message(ChiakiRudp rudp, RudpMessage *message) {  }
chiaki_socket_t * chiaki_get_holepunch_sock(ChiakiHolepunchSession session, ChiakiHolepunchPortType type) { return NULL; }
ChiakiErrorCode chiaki_rudp_send_recv(ChiakiRudp rudp, RudpMessage *message, uint8_t *buf, size_t buf_size, uint16_t remote_counter, RudpPacketType send_type, RudpPacketType recv_type, size_t min_data_size, size_t tries) { return CHIAKI_ERR_UNKNOWN; }
ChiakiErrorCode holepunch_session_create_offer(ChiakiHolepunchSession session) { return CHIAKI_ERR_UNKNOWN; }
void chiaki_holepunch_session_fini(ChiakiHolepunchSession session) {  }
ChiakiRudp chiaki_rudp_init(chiaki_socket_t *sock, ChiakiLog *log) { return NULL; }
void chiaki_get_ps_selected_addr(ChiakiHolepunchSession session, char *ps_ip) {  }
ChiakiErrorCode chiaki_rudp_stop_pipe_select_single(ChiakiRudp rudp, ChiakiStopPipe *stop_pipe, uint64_t timeout) { return CHIAKI_ERR_UNKNOWN; }
ChiakiErrorCode chiaki_rudp_recv_only(ChiakiRudp rudp, size_t buf_size, RudpMessage *message) { return CHIAKI_ERR_UNKNOWN; }
ChiakiHolepunchRegistInfo chiaki_get_regist_info(ChiakiHolepunchSession session) { ChiakiHolepunchRegistInfo none = {0}; return none; }
ChiakiErrorCode chiaki_rudp_send_switch_to_stream_connection_message(ChiakiRudp rudp) { return CHIAKI_ERR_UNKNOWN; }
ChiakiErrorCode chiaki_holepunch_session_punch_hole(ChiakiHolepunchSession session, ChiakiHolepunchPortType port_type) { return CHIAKI_ERR_UNKNOWN; }
ChiakiErrorCode chiaki_rudp_send_ack_message(ChiakiRudp rudp, uint16_t remote_counter) { return CHIAKI_ERR_UNKNOWN; }
ChiakiErrorCode chiaki_rudp_ack_packet(ChiakiRudp rudp, uint16_t counter_to_ack) { return CHIAKI_ERR_UNKNOWN; }
void chiaki_rudp_message_pointers_free(RudpMessage *message) {  }

#ifdef MBEDTLS_ENTROPY_HARDWARE_ALT
// No PS5, o acaso vem do sistema (o mesmo que o helper já usa).
#include <stdlib.h>
int mbedtls_hardware_poll(void *data, unsigned char *out, size_t size, size_t *made) { (void)data; arc4random_buf(out, size); *made = size; return 0; }
#endif
