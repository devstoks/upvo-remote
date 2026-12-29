// SPDX-License-Identifier: AGPL-3.0-only

package com.metallic.chiaki.orbit

import java.io.DataInputStream
import java.io.IOException
import java.net.InetSocketAddress
import java.net.Socket
import java.util.concurrent.LinkedBlockingQueue

/**
 * The screen of a friend's PS5, as its helper passes it on to everyone there (ps5/payload/relay.c):
 * H.264, or HEVC where everyone there can show it, and Opus, as the PS5 made them. Nothing here uses Android; [ScreenPlayer] decodes it.
 */
class RoomScreen(private val address: String, private val ticket: String, private val port: Int = OrbitHelper.PORT, private val hevc: Boolean = false)
{
	interface Listener
	{
		fun live()
		/** The PS5 ended the stream and its helper is opening it again: [live] follows */
		fun waiting()
		/** What the decoder needs before the first picture */
		fun header(data: ByteArray)
		fun picture(data: ByteArray, whole: Boolean)
		fun soundFormat(rate: Int, channels: Int)
		fun sound(data: ByteArray)
	}

	companion object
	{
		/** Why there is no screen, in the helper's order (relay.h) */
		private val REASONS = listOf("ended", "busy", "setup", "passcode", "pairing", "connection", "ended")
		private const val LARGEST = 8 shl 20
		private const val END = '\u0000'

		/** Whether a header or whole picture is HEVC; null when it begins with neither kind's */
		fun isHevc(data: ByteArray): Boolean?
		{
			for(at in 0 until minOf(data.size - 4, 60))
				if(data[at].toInt() == 0 && data[at + 1].toInt() == 0 && data[at + 2].toInt() == 1)
				{
					val first = data[at + 3].toInt() and 0xff
					if(first and 0x81 == 0 && data[at + 4].toInt() == 1 && (first shr 1 in 16..21 || first shr 1 in 32..34))
						return true
					return if(first and 31 == 5 || first and 31 == 7) false else null
				}
			return null
		}
	}

	private class Packet(val kind: Char, val data: ByteArray, val direct: Boolean = false, val whole: Boolean = false)

	private val socket = Socket()
	private val arrived = LinkedBlockingQueue<Packet>()
	@Volatile private var stopped = false
	@Volatile private var over = false

	/** Blocks until the screen ends. Returns why, or null after [stop]. */
	fun run(listener: Listener): String?
	{
		var live = false
		try
		{
			socket.use {
				socket.connect(InetSocketAddress(address, port), 8000)
				socket.tcpNoDelay = true
				// The PS5 may have to pair with itself first, once
				socket.soTimeout = 40000
				socket.getOutputStream().write(("POST /v1/room/watch HTTP/1.1\r\nHost: $address:$port\r\nX-Orbit-Play-Client: 1\r\nX-Upvo-Picture: datagrams\r\n" +
					(if(hevc) "X-Upvo-Video: hevc\r\n" else "") + "Authorization: Bearer $ticket\r\n\r\n").toByteArray(Charsets.US_ASCII))
				val input = DataInputStream(socket.getInputStream().buffered(1 shl 16))
				val head = StringBuilder()
				while(!head.endsWith("\r\n\r\n"))
				{
					head.append(input.readByte().toInt().toChar())
					if(head.length > 2048)
						throw IOException("no answer")
				}
				when(head.split(' ').getOrNull(1))
				{
					"101" -> { }
					"409" -> return "off"
					else -> return "ended"
				}
				Thread({ read(input) }, "Upvo screen").start()
				// The picture and sound come in datagrams where those get through, and otherwise over the connection
				var direct = false
				var picture = 0L
				while(true)
				{
					val packet = arrived.take()
					val kind = packet.kind
					val data = packet.data
					val size = data.size
					if(kind == 'V' || kind == 'A')
					{
						val now = System.nanoTime() / 1000000
						if(packet.direct)
						{
							if(!direct && !packet.whole)
								continue
							direct = true
							picture = now
							if(kind == 'V') listener.picture(data, packet.whole) else listener.sound(data)
							continue
						}
						if(direct && (kind == 'A' || size == 0 || data[0].toInt() != 1 || now - picture < 500))
							continue
						direct = false
					}
					if(kind == 'S' && data.getOrNull(0)?.toInt() == 1)
						direct = false
					when(kind)
					{
						END -> throw IOException("closed")
						'U' -> if(size == 8)
							Thread({ RoomPicture().receive(address, port, data, { over }) { arrived.put(Packet(it.kind, it.data, true, it.whole)) } }, "Upvo picture in").start()
						'S' -> when(data.getOrNull(0)?.toInt())
						{
							2 -> { live = true; listener.live() }
							1 -> if(live) listener.waiting()
							3 -> return if(stopped) null else REASONS.getOrElse(data.getOrNull(1)?.toInt() ?: 5) { "connection" }
							else -> if(live) return if(stopped) null else "ended"
						}
						'H' -> listener.header(data)
						'V' -> if(size > 1) listener.picture(data.copyOfRange(1, size), data[0].toInt() == 1)
						'I' -> if(size == 5) listener.soundFormat((0..3).fold(0) { all, i -> all shl 8 or (data[i].toInt() and 0xff) }, data[4].toInt())
						'A' -> listener.sound(data)
					}
				}
			}
		}
		catch(e: IOException)
		{
			return if(stopped) null else if(live) "ended" else "connection"
		}
		finally
		{
			over = true
		}
	}

	private fun read(input: DataInputStream)
	{
		try
		{
			while(true)
			{
				val kind = input.readByte().toInt().toChar()
				val size = input.readInt()
				if(size < 0 || size > LARGEST)
					break
				arrived.put(Packet(kind, ByteArray(size).also { input.readFully(it) }))
			}
		}
		catch(e: IOException) { }
		arrived.put(Packet(END, ByteArray(0)))
	}

	/** Returns at once; also from the main thread */
	fun stop()
	{
		stopped = true
		Thread({ try { socket.close() } catch(e: IOException) { } }, "Upvo screen stop").start()
	}
}
