// SPDX-License-Identifier: AGPL-3.0-only

package com.metallic.chiaki.orbit

import java.io.IOException
import java.net.InetSocketAddress
import java.net.Socket
import kotlin.math.abs

/** This phone's controller as the PS5 takes it: buttons, sticks from 0 to 255 with 128 at rest, triggers from 0 to 255 */
data class PadState(val buttons: Int = 0, val leftX: Int = 128, val leftY: Int = 128, val rightX: Int = 128, val rightY: Int = 128,
	val l2: Int = 0, val r2: Int = 0)
{
	companion object
	{
		/** Chiaki's button bits, in its order, as the PS5's: cross, circle, square, triangle, left, right, up, down, L1, R1, L3, R3, options, create, touchpad, PS */
		private val BUTTONS = intArrayOf(0x4000, 0x2000, 0x8000, 0x1000, 0x80, 0x20, 0x10, 0x40, 0x400, 0x800, 0x2, 0x4, 0x8, 0x1, 0x100000, 0x10000)

		private fun axis(value: Int) = (128 + Math.round(value * 127 / 32767f)).coerceIn(0, 255)

		/** @param sticks from -32767 to 32767: left x and y, right x and y */
		fun of(chiakiButtons: Int, l2: Int, r2: Int, vararg sticks: Int) = PadState(
			BUTTONS.foldIndexed(0) { bit, all, button -> if(chiakiButtons shr bit and 1 != 0) all or button else all },
			axis(sticks[0]), axis(sticks[1]), axis(sticks[2]), axis(sticks[3]), l2, r2)
	}

	fun bytes() = byteArrayOf('U'.code.toByte(), 0, buttons.toByte(), (buttons shr 8).toByte(), (buttons shr 16).toByte(), (buttons shr 24).toByte(),
		leftX.toByte(), leftY.toByte(), rightX.toByte(), rightY.toByte(), l2.toByte(), r2.toByte())

	val resting get() = buttons == 0 && l2 == 0 && r2 == 0 && listOf(leftX, leftY, rightX, rightY).all { abs(it - 128) < 8 }
}

/**
 * A friend's own controller on the PS5 (ps5/payload/room.c), over one connection that comes back
 * by itself. What the friend may use is enforced there; [allowed] only tells this phone.
 */
class RoomChannel(private val address: String, private val ticket: String, private val port: Int = OrbitHelper.PORT,
	/** Something here changed. On a thread of its own. */
	private val changed: () -> Unit = {})
{
	enum class Pad { MAKING, LIVE, FAILED }

	@Volatile var connected = false; private set
	/** The PS5 no longer knows this friend: removed, or the helper restarted */
	@Volatile var gone = false; private set
	@Volatile var allowed = 7; private set
	@Volatile var pad = Pad.MAKING; private set

	private val lock = Object()
	private var state = PadState()
	private var fresh = false
	private var stopping = false
	private var socket: Socket? = null

	fun start() = apply { Thread(::run, "Upvo controller").apply { isDaemon = true; start() } }

	fun send(state: PadState) = synchronized(lock) {
		if(state != this.state)
		{
			this.state = state
			fresh = true
			lock.notifyAll()
		}
	}

	/** Returns at once; also called on the main thread, where Android allows no network */
	fun stop()
	{
		val open = synchronized(lock) {
			stopping = true
			lock.notifyAll()
			socket
		}
		if(open != null)
			Thread({ try { open.close() } catch(e: IOException) { } }, "Upvo controller stop").start()
	}

	private fun stopped() = synchronized(lock) { stopping }

	private fun rest(ms: Long) = synchronized(lock) { if(!stopping) lock.wait(ms) }

	private fun open(): Socket?
	{
		val made = Socket()
		try
		{
			made.connect(InetSocketAddress(address, port), 5000)
			made.tcpNoDelay = true
			made.soTimeout = 6000
			made.getOutputStream().write(("POST /v1/room/play HTTP/1.1\r\nHost: $address:$port\r\nX-Orbit-Play-Client: 1\r\n" +
				"Authorization: Bearer $ticket\r\n\r\n").toByteArray(Charsets.US_ASCII))
			val head = StringBuilder()
			while(!head.endsWith("\r\n\r\n"))
			{
				val next = made.getInputStream().read()
				if(next < 0 || head.length > 2048)
					throw IOException("no answer")
				head.append(next.toChar())
			}
			when(head.split(' ').getOrNull(1))
			{
				"101" -> return made
				"401", "403", "404" -> { made.close(); return null }
			}
			throw IOException("refused")
		}
		catch(e: IOException)
		{
			made.close()
			throw e
		}
	}

	private fun run()
	{
		while(!stopped())
		{
			val made = try { open() } catch(e: IOException) { rest(1000); continue }
			if(made == null)
			{
				gone = true
				break
			}
			val listener = Thread({ listen(made) }, "Upvo controller listener")
			synchronized(lock) {
				socket = made
				fresh = true
			}
			connected = true
			listener.isDaemon = true
			listener.start()
			changed()
			speak(made)
			try { made.close() } catch(e: IOException) { }
			listener.join(3000)
			synchronized(lock) { socket = null }
			connected = false
			if(!stopped())
				changed()
			rest(300)
		}
		if(gone && !stopped())
			changed()
	}

	private fun speak(made: Socket)
	{
		try
		{
			while(true)
			{
				val data = synchronized(lock) {
					if(!fresh && !stopping && connected)
						lock.wait(500)
					if(stopping || !connected)
						return
					fresh = false
					state.bytes()
				}
				made.getOutputStream().write(data)
			}
		}
		catch(e: IOException) { }
	}

	private fun listen(made: Socket)
	{
		val word = ByteArray(4)
		try
		{
			while(true)
			{
				var have = 0
				while(have < 4)
				{
					val n = made.getInputStream().read(word, have, 4 - have)
					if(n < 0)
						throw IOException("closed")
					have += n
				}
				val pad = when(word[2].toInt()) { 1 -> Pad.LIVE; 2 -> Pad.FAILED; else -> Pad.MAKING }
				if(word[1].toInt() != allowed || pad != this.pad)
				{
					allowed = word[1].toInt()
					this.pad = pad
					changed()
				}
			}
		}
		catch(e: IOException) { }
		synchronized(lock) {
			connected = false
			lock.notifyAll()
		}
	}
}
