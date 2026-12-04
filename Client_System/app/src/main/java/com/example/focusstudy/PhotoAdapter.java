package com.example.focusstudy;

import android.graphics.Bitmap;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageView;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.recyclerview.widget.RecyclerView;

import java.util.ArrayList;
import java.util.List;

/** 세션 감지 사진 2열 격자 (Image 목록·획득 API 로 받은 사진) */
public class PhotoAdapter extends RecyclerView.Adapter<PhotoAdapter.Holder> {

    public static final class Item {
        public final int imageId;
        public final String title;
        public final String time;
        public final Bitmap bitmap;

        public Item(int imageId, String title, String time, Bitmap bitmap) {
            this.imageId = imageId;
            this.title = title;
            this.time = time;
            this.bitmap = bitmap;
        }
    }

    public interface OnPhotoClick {
        void onPhotoClick(Item item);
    }

    private final List<Item> items = new ArrayList<>();
    private final OnPhotoClick listener;

    public PhotoAdapter(OnPhotoClick listener) {
        this.listener = listener;
    }

    public void setItems(List<Item> list) {
        items.clear();
        items.addAll(list);
        notifyDataSetChanged();
    }

    @NonNull
    @Override
    public Holder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
        return new Holder(LayoutInflater.from(parent.getContext()).inflate(R.layout.item_image, parent, false));
    }

    @Override
    public void onBindViewHolder(@NonNull Holder holder, int position) {
        Item item = items.get(position);
        holder.image.setImageBitmap(item.bitmap);
        holder.title.setText(item.title);
        holder.meta.setText(item.time);
        holder.itemView.setOnClickListener(v -> listener.onPhotoClick(item));
    }

    @Override
    public int getItemCount() {
        return items.size();
    }

    static final class Holder extends RecyclerView.ViewHolder {
        final ImageView image;
        final TextView title;
        final TextView meta;

        Holder(View v) {
            super(v);
            image = v.findViewById(R.id.imageViewItem);
            title = v.findViewById(R.id.textTitle);
            meta = v.findViewById(R.id.textMeta);
        }
    }
}
