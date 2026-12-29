// SPDX-License-Identifier: AGPL-3.0-only

package com.metallic.chiaki.orbit

import java.io.IOException
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.SocketTimeoutException
import java.nio.ByteBuffer

/**
 * The picture and sound of a shared screen in datagrams (ps5/payload/relay.c), the same as
 * app/orbit_play/picture.py. Over one connection, a lost piece holds back every picture after it.
 * Here each picture comes in pieces with some to spare: what is missing is worked out from those,
 * or asked for again, and if it doesn't come in time the PS5 sends a whole picture.
 */
class RoomPicture
{
	class Part(val kind: Char, val data: ByteArray, val whole: Boolean)

	private class Picture(val k: Int, val blocks: Int, val whole: Boolean, val size: Int, val seen: Long)
	{
		val pieces = Array(blocks) { HashMap<Int, ByteArray>() }
		var done: ByteArray? = null
	}

	companion object
	{
		private const val HEAD = 22
		/** How long one picture may hold back the next ones, in ms */
		private const val LATE = 200L
		/** Between two requests for the same pieces */
		private const val AGAIN = 45L
		private const val SILENT = 2000L
		private const val ALL = 255

		private val times = Array(256) { a -> ByteArray(256) { b ->
			var x = a; var y = b; var r = 0
			while(y != 0) { if(y and 1 != 0) r = r xor x; x = x shl 1; if(x and 256 != 0) x = x xor 0x11d; y = y shr 1 }
			r.toByte()
		} }
		private val inverse = IntArray(256) { a -> if(a == 0) 0 else times[a].indexOf(1) }

		private fun add(to: ByteArray, from: ByteArray, by: Int)
		{
			val row = times[by]
			for(n in to.indices)
				to[n] = (to[n].toInt() xor row[from[n].toInt() and 0xff].toInt()).toByte()
		}

		/** The k pieces of a block in place, from any k of its pieces and spare ones */
		internal fun restore(pieces: HashMap<Int, ByteArray>, k: Int)
		{
			val missing = (0 until k).filter { it !in pieces }
			if(missing.isEmpty())
				return
			val spare = pieces.keys.filter { it >= k }.sorted().take(missing.size)
			val rows = spare.map { i -> IntArray(missing.size) { inverse[(255 - (i - k)) xor missing[it]] } }.toMutableList()
			val sums = spare.map { i ->
				pieces.getValue(i).copyOf().also { sum -> for(j in 0 until k) pieces[j]?.let { add(sum, it, inverse[(255 - (i - k)) xor j]) } }
			}.toMutableList()
			for(at in missing.indices)
			{
				val pivot = (at until missing.size).first { rows[it][at] != 0 }
				rows[at] = rows[pivot].also { rows[pivot] = rows[at] }
				sums[at] = sums[pivot].also { sums[pivot] = sums[at] }
				val by = times[inverse[rows[at][at]]]
				for(n in rows[at].indices) rows[at][n] = by[rows[at][n]].toInt() and 0xff
				for(n in sums[at].indices) sums[at][n] = by[sums[at][n].toInt() and 0xff]
				for(r in missing.indices)
				{
					val factor = rows[r][at]
					if(r == at || factor == 0)
						continue
					for(n in rows[r].indices) rows[r][n] = rows[r][n] xor (times[factor][rows[at][n]].toInt() and 0xff)
					add(sums[r], sums[at], factor)
				}
			}
			missing.forEachIndexed { n, j -> pieces[j] = sums[n] }
		}
	}

	private val pictures = HashMap<Long, Picture>()
	/** The picture that comes now; -1 while only a whole one will do */
	private var next = -1L
	private var newest = 0L
	private val known = HashMap<Long, Long>()
	private val asked = HashMap<Long, Long>()
	private var sound = 0L
	private var last = 0L
	private var top = -1L
	private var counted = 0L
	private var came = 0L
	private var base = 0
	private var windowStart = 0L
	private var windowBest = 0
	private var behind = -1

	private fun apart(one: Int, other: Int) = ((one - other + 0x8000) and 0xffff) - 0x8000

	/** What a datagram completes, in order. now: milliseconds, from any start */
	fun add(data: ByteArray, length: Int, now: Long): List<Part>
	{
		if(length <= HEAD)
			return emptyList()
		val head = ByteBuffer.wrap(data, 0, length)
		val kind = head.get().toInt().toChar()
		val block = head.get().toInt() and 0xff; val piece = head.get().toInt() and 0xff; val k = head.get().toInt() and 0xff
		val number = head.int.toLong() and 0xffffffffL
		val blocks = head.get().toInt() and 0xff; val whole = head.get().toInt() != 0
		val size = head.int
		val count = head.int.toLong() and 0xffffffffL; val sent = head.short.toInt() and 0xffff
		if(kind != 'V' && kind != 'A')
			return emptyList()
		measure(count, sent, now)
		last = now
		val content = data.copyOfRange(HEAD, length)
		if(kind == 'A')
			return sound(number, content)
		if(k == 0 || blocks == 0 || block >= blocks || size <= 0 || size.toLong() > blocks.toLong() * k * content.size || next >= 0 && number < next)
			return emptyList()
		newest = maxOf(newest, number)
		if(number !in pictures && next < 0 && !whole)
			return emptyList()
		val picture = pictures.getOrPut(number) { Picture(k, blocks, whole, size, now) }
		if(picture.done != null || picture.k != k || picture.blocks != blocks || picture.size != size)
			return emptyList()
		val have = picture.pieces[block]
		if(have.size < k && have.values.firstOrNull().let { it == null || it.size == content.size })
			have[piece] = content
		if(picture.pieces.any { it.size < k })
			return emptyList()
		val done = ByteArray(size)
		var at = 0
		for(part in picture.pieces)
		{
			restore(part, k)
			for(j in 0 until k)
			{
				val from = part.getValue(j)
				val room = minOf(from.size, size - at)
				if(room > 0) { System.arraycopy(from, 0, done, at, room); at += room }
			}
			part.clear()
		}
		picture.done = done
		return out()
	}

	private fun out(): List<Part>
	{
		val out = ArrayList<Part>()
		while(true)
		{
			if(pictures[next]?.done == null)
				// A later whole picture that is ready needs nothing from the ones before it
				next = pictures.filter { it.value.whole && it.value.done != null && it.key > next }.keys.maxOrNull() ?: return out
			val ready = pictures.getValue(next)
			out += Part('V', ready.done!!, ready.whole)
			next++
			pictures.keys.removeAll { it < next }
			known.keys.removeAll { it < next }
			asked.keys.removeAll { it < next }
		}
	}

	private fun sound(number: Long, content: ByteArray): List<Part>
	{
		val found = ArrayList<ByteArray>()
		var at = 0
		while(at + 2 <= content.size && found.size < 2)
		{
			val size = (content[at].toInt() and 0xff shl 8) or (content[at + 1].toInt() and 0xff)
			if(at + 2 + size > content.size)
				break
			found += content.copyOfRange(at + 2, at + 2 + size)
			at += 2 + size
		}
		val out = ArrayList<Part>()
		for(back in 1 downTo 0)
		{
			val data = found.getOrNull(back) ?: continue
			if(data.isEmpty() || number - back <= sound)
				continue
			if(sound > 0 || back == 0)
				out += Part('A', data, false)
			sound = number - back
		}
		return out
	}

	private fun measure(count: Long, sent: Int, now: Long)
	{
		val took = ((now and 0xffff).toInt() - sent) and 0xffff
		if(top < 0) { top = count - 1; base = took; windowStart = now; windowBest = took }
		if(count > top) { counted += minOf(count - top, 1000); top = count }
		came++
		// The quickest of the last half minute or so, in case the route or the clocks change
		if(now - windowStart > 30000) { base = windowBest; windowStart = now; windowBest = took }
		if(apart(took, windowBest) < 0) windowBest = took
		var off = apart(took, base)
		if(off < 0) { base = took; off = 0 }
		behind = if(behind < 0) off else minOf(behind, off)
	}

	/** Pictures wait for missing pieces that can be asked for now */
	fun waits(now: Long): Boolean
	{
		val number = if(next >= 0) next else begins(now) ?: return false
		return newest > number && now - (asked[number] ?: -AGAIN) >= AGAIN
	}

	/** The whole picture that is coming in to begin with */
	private fun begins(now: Long) = if(next >= 0) null else pictures.filter { (number, it) ->
		it.whole && it.done == null && now - it.seen < 1000 && now - (known[number] ?: now) <= LATE }.keys.maxOrNull()

	private fun missing(now: Long): List<Triple<Long, Int, Int>>
	{
		val begins = begins(now)
		if(next < 0 && begins == null)
			return emptyList()
		val wanted = ArrayList<Triple<Long, Int, Int>>()
		for(number in if(begins == null) next until minOf(newest, next + 12) else begins until minOf(newest, begins + 1))
		{
			val picture = pictures[number]
			if(picture?.done != null)
				continue
			if(now - known.getOrPut(number) { now } > LATE)
			{
				next = -1       // from the next whole picture on
				pictures.keys.removeAll { it <= number || !pictures.getValue(it).whole }
				known.clear(); asked.clear()
				return emptyList()
			}
			if(now - (asked[number] ?: -AGAIN) < AGAIN)
				continue
			asked[number] = now
			if(picture == null)
				wanted += Triple(number, 0, ALL)
			else
				picture.pieces.forEachIndexed { block, have ->
					(0 until picture.k).filter { it !in have }.take(maxOf(0, picture.k - have.size)).forEach { wanted += Triple(number, block, it) }
				}
		}
		return wanted.take(40)
	}

	/** What the PS5's helper is told: how it arrives, and what is missing */
	fun report(secret: ByteArray, now: Long, started: Long, hurried: Boolean): ByteArray
	{
		val wanted = missing(now)
		if(hurried)
			return pack(secret, 0, 65535, 0, wanted)
		val lost = if(counted > 0) (maxOf(0, counted - came) * 1000 / counted).toInt() else 0
		val late = maxOf(0, behind)
		counted = 0; came = 0; behind = -1
		val flags = (if(next < 0 && last > 0 && begins(now) == null) 1 else 0) or (if(now - (if(last > 0) last else started) > SILENT) 4 else 0)
		return pack(secret, flags, minOf(lost, 1000), minOf(late, 60000), wanted)
	}

	private fun pack(secret: ByteArray, flags: Int, lost: Int, late: Int, wanted: List<Triple<Long, Int, Int>>): ByteArray
	{
		val out = ByteBuffer.allocate(15 + 6 * wanted.size).put('U'.code.toByte()).put(secret).put(flags.toByte())
			.putShort(lost.toShort()).putShort(late.toShort()).put(wanted.size.toByte())
		wanted.forEach { out.putInt(it.first.toInt()).put(it.second.toByte()).put(it.third.toByte()) }
		return out.array()
	}

	/** Asks for datagrams and gives what they complete to [give], until [stopping] */
	fun receive(address: String, port: Int, secret: ByteArray, stopping: () -> Boolean, give: (Part) -> Unit)
	{
		try
		{
			DatagramSocket().use { socket ->
				socket.receiveBufferSize = 1 shl 20
				socket.connect(InetAddress.getByName(address), port)
				socket.soTimeout = 15
				val packet = DatagramPacket(ByteArray(2048), 2048)
				fun clock() = System.nanoTime() / 1000000 + 1
				val started = clock()
				var said = started - 1000
				while(!stopping())
				{
					var length = 0
					try { packet.length = 2048; socket.receive(packet); length = packet.length }
					catch(e: SocketTimeoutException) { }
					catch(e: IOException) { Thread.sleep(100) }     // nobody listens there: the connection carries the picture
					val now = clock()
					if(length > 0)
						add(packet.data, length, now).forEach(give)
					val regular = now - said >= 100
					if(regular || waits(now))
					{
						if(regular) said = now
						val report = report(secret, now, started, !regular)
						try { socket.send(DatagramPacket(report, report.size)) } catch(e: IOException) { }
					}
				}
			}
		}
		catch(e: IOException) { }
		catch(e: InterruptedException) { }
	}
}
