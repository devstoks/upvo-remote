// SPDX-License-Identifier: AGPL-3.0-only

package com.metallic.chiaki.orbit

import org.json.JSONException
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/** Newer versions of this app, from its releases on GitHub. Calls block. Nothing about the phone or the PS5 is sent. */
object Updates
{
	class Release(val version: String, val file: String, val size: Long, val sha256: String)

	private const val REPOSITORY = "devstoks/upvo-remote"
	private const val LARGEST = 300L shl 20
	private val VERSION = Regex("([0-9]{1,4})\\.([0-9]{1,4})\\.([0-9]{1,4})(?:-(alpha|beta|rc)\\.?([0-9]{1,4}))?")

	/** An orderable form of a version, or null */
	internal fun order(version: String): List<Int>?
	{
		val (major, minor, patch, stage, number) = VERSION.matchEntire(version)?.destructured ?: return null
		return listOf(major.toInt(), minor.toInt(), patch.toInt(), listOf("alpha", "beta", "rc", "").indexOf(stage), number.toIntOrNull() ?: 0)
	}

	internal fun newer(candidate: String, current: String): Boolean
	{
		val a = order(candidate) ?: return false
		val b = order(current) ?: return false
		return a.zip(b).firstOrNull { it.first != it.second }?.let { it.first > it.second } ?: false
	}

	private fun open(address: String): HttpURLConnection
	{
		val made = URL(address).openConnection() as HttpURLConnection
		made.connectTimeout = 15000
		made.readTimeout = 30000
		made.setRequestProperty("User-Agent", "UPVO-Remote")
		if(made.responseCode != 200 || made.url.protocol != "https")
		{
			made.disconnect()
			throw OrbitException("update_failed")
		}
		return made
	}

	private fun text(address: String): JSONObject
	{
		val connection = open(address)
		val data = connection.inputStream.use { input ->
			val out = java.io.ByteArrayOutputStream()
			val part = ByteArray(8192)
			while(out.size() < 512 * 1024)
			{
				val n = input.read(part)
				if(n < 0)
					break
				out.write(part, 0, n)
			}
			out.toString("UTF-8")
		}
		return JSONObject(data)
	}

	/** The newest release, or null when [current] is it */
	fun look(current: String): Release? = try
	{
		val version = text("https://api.github.com/repos/$REPOSITORY/releases/latest").optString("tag_name").removePrefix("v")
		if(!newer(version, current)) null else
		{
			val list = text("https://github.com/$REPOSITORY/releases/download/v$version/release.json").getJSONArray("artifacts")
			val entry = (0 until list.length()).map { list.getJSONObject(it) }.firstOrNull { it.optString("file") == "UPVORemote-$version-android.apk" }
				?: throw OrbitException("update_failed")
			Release(version, entry.getString("file"), entry.getLong("bytes"), entry.getString("sha256")).also {
				if(it.size !in 1..LARGEST || !isToken(it.sha256))
					throw OrbitException("update_failed")
			}
		}
	}
	catch(e: IOException) { throw OrbitException("update_failed") }
	catch(e: JSONException) { throw OrbitException("update_failed") }

	/** Downloads into folder and checks it against the release's own list */
	fun download(release: Release, folder: File, progress: (Int) -> Unit): File
	{
		folder.mkdirs()
		folder.listFiles()?.forEach { it.delete() }
		val file = File(folder, "update.apk")
		val digest = MessageDigest.getInstance("SHA-256")
		var done = 0L
		try
		{
			open("https://github.com/$REPOSITORY/releases/download/v${release.version}/${release.file}").inputStream.use { input ->
				file.outputStream().use { out ->
					val part = ByteArray(1 shl 16)
					while(done <= release.size)
					{
						val n = input.read(part)
						if(n < 0)
							break
						out.write(part, 0, n)
						digest.update(part, 0, n)
						done += n
						progress((done * 100 / release.size).toInt())
					}
				}
			}
		}
		catch(e: IOException)
		{
			file.delete()
			throw OrbitException("update_failed")
		}
		if(done != release.size || digest.digest().joinToString("") { "%02x".format(it.toInt() and 0xff) } != release.sha256)
		{
			file.delete()
			throw OrbitException("update_failed")
		}
		return file
	}
}
